from __future__ import annotations

import pytest

from scripts.phase33_latency_benchmark import run_benchmark


@pytest.mark.asyncio
async def test_phase33_benchmark_keeps_n8n_out_of_read_path() -> None:
    result = await run_benchmark(iterations=5)

    assert result["synthetic"] is True
    assert result["temporary_storage_cleaned"] is True
    assert result["receipt_count"] == 5
    assert result["n8n_engine_included"] is False
    assert result["decision"] == "keep_n8n_out_of_read_path"
    assert result["direct_read_median_ms"] >= 0
    assert result["n8n_compatible_trigger_lower_bound_median_ms"] >= 0
