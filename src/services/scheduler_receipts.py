"""Durable, payload-free approval receipts for scheduled actions."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any

from src.core.types import DataClassification, SessionMode

MAX_RECEIPTS = 4096
MAX_RECEIPT_FILE_BYTES = 2 * 1024 * 1024
_APPROVAL_ID = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class SchedulerReceipt:
    task_id: int
    fingerprint: str
    approval_ref: str
    approved_at: str
    origin: str
    session_mode: str
    data_classification: str


class SchedulerReceiptStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = RLock()
        self._key = secrets.token_bytes(32)
        self._receipts: dict[int, SchedulerReceipt] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            if self._path.stat().st_size > MAX_RECEIPT_FILE_BYTES:
                return
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 2:
                return
            key_hex = raw.get("key")
            items = raw.get("receipts")
            if (
                not isinstance(key_hex, str)
                or not re.fullmatch(r"[0-9a-f]{64}", key_hex)
                or not isinstance(items, list)
                or len(items) > MAX_RECEIPTS
            ):
                return
            loaded: dict[int, SchedulerReceipt] = {}
            for item in items:
                if not isinstance(item, dict):
                    return
                receipt = SchedulerReceipt(
                    task_id=item["task_id"],
                    fingerprint=item["fingerprint"],
                    approval_ref=item["approval_ref"],
                    approved_at=item["approved_at"],
                    origin=item["origin"],
                    session_mode=item["session_mode"],
                    data_classification=item["data_classification"],
                )
                if (
                    not isinstance(receipt.task_id, int)
                    or receipt.task_id < 1
                    or not isinstance(receipt.fingerprint, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", receipt.fingerprint)
                    or not isinstance(receipt.approval_ref, str)
                    or not re.fullmatch(r"[0-9a-f]{16}", receipt.approval_ref)
                    or not isinstance(receipt.approved_at, str)
                    or receipt.origin != "interactive"
                    or receipt.session_mode != SessionMode.PUBLIC_RESEARCH.value
                    or receipt.data_classification != DataClassification.PUBLIC.value
                ):
                    return
                loaded[receipt.task_id] = receipt
            self._key = bytes.fromhex(key_hex)
            self._receipts = loaded
        except (KeyError, OSError, TypeError, ValueError):
            # Corrupt receipts fail closed. A later approved schedule will
            # replace this state atomically with a new key.
            self._receipts = {}

    @staticmethod
    def _normalized_task(task: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": task.get("id"),
            "title": task.get("title"),
            "prompt": task.get("prompt"),
            "run_at": task.get("run_at"),
            "cron": task.get("cron"),
            "channel": task.get("channel"),
        }

    def _fingerprint(self, task: dict[str, Any]) -> str:
        payload = json.dumps(
            self._normalized_task(task),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self._path.parent, 0o700)
        except OSError:
            pass
        payload = {
            "version": 2,
            "key": self._key.hex(),
            "receipts": [
                asdict(receipt)
                for receipt in sorted(
                    self._receipts.values(),
                    key=lambda item: item.task_id,
                )
            ],
        }
        temp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(temp_path, 0o600)
        except OSError:
            pass
        temp_path.replace(self._path)
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

    def record(
        self,
        task: dict[str, Any],
        *,
        approval_id: str,
        origin: str,
        session_mode: SessionMode,
        data_classification: DataClassification,
    ) -> None:
        task_id = task.get("id")
        if (
            not isinstance(task_id, int)
            or task_id < 1
            or not _APPROVAL_ID.fullmatch(approval_id)
            or origin != "interactive"
            or session_mode != SessionMode.PUBLIC_RESEARCH
            or data_classification != DataClassification.PUBLIC
        ):
            raise ValueError("Bằng chứng approval scheduler không hợp lệ.")
        with self._lock:
            if len(self._receipts) >= MAX_RECEIPTS and task_id not in self._receipts:
                raise RuntimeError("Đã đạt giới hạn scheduler approval receipts.")
            self._receipts[task_id] = SchedulerReceipt(
                task_id=task_id,
                fingerprint=self._fingerprint(task),
                approval_ref=hashlib.sha256(approval_id.encode("ascii")).hexdigest()[:16],
                approved_at=datetime.now(timezone.utc).isoformat(),
                origin=origin,
                session_mode=session_mode.value,
                data_classification=data_classification.value,
            )
            self._save()

    def is_authorized(self, task: dict[str, Any]) -> bool:
        task_id = task.get("id")
        if not isinstance(task_id, int):
            return False
        with self._lock:
            receipt = self._receipts.get(task_id)
            if receipt is None:
                return False
            expected = self._fingerprint(task)
            return hmac.compare_digest(receipt.fingerprint, expected)

    def revoke(self, task_id: int) -> bool:
        with self._lock:
            if self._receipts.pop(task_id, None) is None:
                return False
            self._save()
            return True
