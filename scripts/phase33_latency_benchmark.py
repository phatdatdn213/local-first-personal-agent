#!/usr/bin/env python3
"""Synthetic lower-bound benchmark for Phase 33 read-path placement."""

from __future__ import annotations

import asyncio
import json
import statistics
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.services.daily_secretary_automation import DailySecretaryAutomationService
from src.services.secretary_automation_receipts import SecretaryAutomationReceiptStore


class _SyntheticReads:
    async def get_daily_briefing(self, **values: Any) -> dict[str, Any]:
        return {
            "schema_version": "assistant_daily_briefing.v1",
            "date": values["local_date"].isoformat(),
            "categories": {
                "due_or_overdue": [],
                "projects_missing_next_action": [],
                "new_work_results": [],
                "research_needs_review": [],
                "pending_proposals": [],
            },
        }


class _UnusedActivity:
    def review(self, **_values: Any) -> dict[str, Any]:
        raise AssertionError("activity_not_expected")


async def run_benchmark(iterations: int = 25) -> dict[str, Any]:
    if not 5 <= iterations <= 90:
        raise ValueError("benchmark_iterations_invalid")
    reads = _SyntheticReads()
    direct: list[float] = []
    transported: list[float] = []
    with tempfile.TemporaryDirectory(prefix="phase33-benchmark-") as directory:
        automation = DailySecretaryAutomationService(
            reads=reads,  # type: ignore[arg-type]
            activity=_UnusedActivity(),  # type: ignore[arg-type]
            receipts=SecretaryAutomationReceiptStore(Path(directory) / "receipts.json"),
            proposals=None,
            clock=lambda: datetime(2026, 9, 8, tzinfo=timezone.utc),
        )
        start_date = date(2026, 1, 1)
        for index in range(iterations):
            current_date = start_date + timedelta(days=index)
            started = time.perf_counter_ns()
            await reads.get_daily_briefing(
                local_date=current_date,
                timezone_name="Asia/Ho_Chi_Minh",
                generated_at=datetime(2026, 9, 8, tzinfo=timezone.utc),
            )
            direct.append((time.perf_counter_ns() - started) / 1_000_000)

            trigger = {
                "schema_version": "secretary_automation_trigger.v1",
                "workflow": "morning_briefing",
                "trigger_kind": "schedule",
                "occurred_at": f"{current_date.isoformat()}T07:00:00+07:00",
                "timezone": "Asia/Ho_Chi_Minh",
                "data_class": "local_only",
            }
            transported_input = json.loads(json.dumps(trigger, separators=(",", ":")))
            started = time.perf_counter_ns()
            result = await automation.run(transported_input)
            transported.append((time.perf_counter_ns() - started) / 1_000_000)
            if result["state"] != "completed" or result["duplicate"]:
                raise RuntimeError("benchmark_trigger_not_terminal")
        receipt_count = len(
            SecretaryAutomationReceiptStore(Path(directory) / "receipts.json").list_recent(
                limit=iterations
            )
        )
    direct_median = statistics.median(direct)
    transported_median = statistics.median(transported)
    return {
        "schema_version": "phase33_latency_benchmark.v1",
        "synthetic": True,
        "temporary_storage_cleaned": not Path(directory).exists(),
        "iterations": iterations,
        "direct_read_median_ms": round(direct_median, 6),
        "n8n_compatible_trigger_lower_bound_median_ms": round(transported_median, 6),
        "n8n_engine_included": False,
        "receipt_count": receipt_count,
        "decision": "keep_n8n_out_of_read_path",
    }


def main() -> int:
    print(json.dumps(asyncio.run(run_benchmark()), sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
