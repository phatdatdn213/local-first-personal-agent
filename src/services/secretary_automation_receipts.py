"""Payload-free durable receipts for daily secretary triggers."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from src.core.daily_secretary_automation import (
    AutomationState,
    AutomationTrigger,
    AutomationWorkflow,
    automation_fingerprint,
)

MAX_AUTOMATION_RECEIPTS = 4096
MAX_AUTOMATION_RECEIPT_BYTES = 2 * 1024 * 1024
_HEX_32 = re.compile(r"^[0-9a-f]{32}$")
_HEX_64 = re.compile(r"^[0-9a-f]{64}$")


class AutomationReceiptError(RuntimeError):
    """Safe receipt failure containing only a stable code."""


@dataclass(frozen=True, slots=True)
class AutomationReceipt:
    idempotency_key: str
    fingerprint: str
    workflow: str
    state: str
    started_at: str
    finished_at: str | None = None
    outcome_code: str | None = None
    result_fingerprint: str | None = None

    def public_dict(self) -> dict[str, str | None]:
        return asdict(self)


class SecretaryAutomationReceiptStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = RLock()
        self._receipts: dict[str, AutomationReceipt] = {}
        self._available = True
        self._load()

    @staticmethod
    def _valid(receipt: AutomationReceipt) -> bool:
        return (
            _HEX_32.fullmatch(receipt.idempotency_key) is not None
            and _HEX_64.fullmatch(receipt.fingerprint) is not None
            and receipt.workflow in {item.value for item in AutomationWorkflow}
            and receipt.state in {item.value for item in AutomationState}
            and isinstance(receipt.started_at, str)
            and (receipt.finished_at is None or isinstance(receipt.finished_at, str))
            and (receipt.outcome_code is None or isinstance(receipt.outcome_code, str))
            and (
                receipt.result_fingerprint is None
                or _HEX_64.fullmatch(receipt.result_fingerprint) is not None
            )
        )

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            if self._path.stat().st_size > MAX_AUTOMATION_RECEIPT_BYTES:
                raise ValueError
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:
                raise ValueError
            items = raw.get("receipts")
            if not isinstance(items, list) or len(items) > MAX_AUTOMATION_RECEIPTS:
                raise ValueError
            loaded: dict[str, AutomationReceipt] = {}
            interrupted = False
            now = datetime.now(timezone.utc).isoformat()
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError
                receipt = AutomationReceipt(**item)
                if not self._valid(receipt) or receipt.idempotency_key in loaded:
                    raise ValueError
                if receipt.state == AutomationState.CLAIMED.value:
                    receipt = replace(
                        receipt,
                        state=AutomationState.NEEDS_REVIEW.value,
                        finished_at=now,
                        outcome_code="automation_interrupted_unknown",
                    )
                    interrupted = True
                loaded[receipt.idempotency_key] = receipt
            self._receipts = loaded
            if interrupted:
                self._save()
        except (OSError, TypeError, ValueError):
            self._available = False
            self._receipts = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self._path.parent, 0o700)
        except OSError:
            pass
        payload = {
            "version": 1,
            "receipts": [
                asdict(item)
                for item in sorted(self._receipts.values(), key=lambda value: value.started_at)
            ],
        }
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self._path)
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

    def claim(self, trigger: AutomationTrigger) -> tuple[AutomationReceipt, bool]:
        if not self._available:
            raise AutomationReceiptError("automation_receipt_store_unavailable")
        fingerprint = automation_fingerprint(trigger)
        with self._lock:
            existing = self._receipts.get(trigger.idempotency_key)
            if existing is not None:
                if existing.fingerprint != fingerprint:
                    raise AutomationReceiptError("automation_idempotency_conflict")
                return existing, True
            if len(self._receipts) >= MAX_AUTOMATION_RECEIPTS:
                raise AutomationReceiptError("automation_receipt_capacity")
            receipt = AutomationReceipt(
                idempotency_key=trigger.idempotency_key,
                fingerprint=fingerprint,
                workflow=trigger.workflow.value,
                state=AutomationState.CLAIMED.value,
                started_at=datetime.now(timezone.utc).isoformat(),
            )
            self._receipts[receipt.idempotency_key] = receipt
            self._save()
            return receipt, False

    def finish(
        self,
        idempotency_key: str,
        *,
        state: AutomationState,
        outcome_code: str,
        result_fingerprint: str | None = None,
    ) -> AutomationReceipt:
        if state is AutomationState.CLAIMED:
            raise AutomationReceiptError("automation_terminal_state_invalid")
        with self._lock:
            current = self._receipts.get(idempotency_key)
            if current is None or current.state != AutomationState.CLAIMED.value:
                raise AutomationReceiptError("automation_receipt_not_claimed")
            receipt = replace(
                current,
                state=state.value,
                finished_at=datetime.now(timezone.utc).isoformat(),
                outcome_code=outcome_code,
                result_fingerprint=result_fingerprint,
            )
            self._receipts[idempotency_key] = receipt
            self._save()
            return receipt

    def list_recent(self, *, limit: int = 50) -> tuple[AutomationReceipt, ...]:
        if not self._available:
            raise AutomationReceiptError("automation_receipt_store_unavailable")
        if not 1 <= limit <= 100:
            raise AutomationReceiptError("automation_receipt_limit_invalid")
        with self._lock:
            return tuple(
                sorted(
                    self._receipts.values(),
                    key=lambda value: value.started_at,
                    reverse=True,
                )[:limit]
            )


__all__ = [
    "AutomationReceipt",
    "AutomationReceiptError",
    "SecretaryAutomationReceiptStore",
]
