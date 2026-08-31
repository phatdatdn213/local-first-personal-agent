"""Exact offline contract for the Phase 24 macOS runtime change."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re


SCHEMA = "always_ready_runtime_plan.v1"
PROFILE = "tailnet_work_write"
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")


class AlwaysReadyPlanError(ValueError):
    pass


def _canonical(document: dict[str, object]) -> bytes:
    return json.dumps(document, separators=(",", ":"), sort_keys=True).encode("utf-8")


@dataclass(frozen=True, slots=True)
class AlwaysReadyPlan:
    created_at: str
    expires_at: str
    port: int
    backup_hour: int
    backup_minute: int
    retention: int
    fingerprint: str

    def unsigned_document(self) -> dict[str, object]:
        return {
            "backup": {
                "encrypted": True,
                "hour": self.backup_hour,
                "minute": self.backup_minute,
                "retention": self.retention,
            },
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "funnel": "forbidden",
            "launch_agents": ["private_runtime", "scheduled_backup"],
            "port": self.port,
            "profile": PROFILE,
            "restore": "approval_required",
            "schema": SCHEMA,
            "serve": "private",
        }

    def document(self) -> dict[str, object]:
        return {**self.unsigned_document(), "fingerprint": self.fingerprint}

    def validate(self, approved_fingerprint: str, *, now: datetime) -> None:
        if not _FINGERPRINT.fullmatch(approved_fingerprint):
            raise AlwaysReadyPlanError("always_ready_fingerprint_invalid")
        expected = hashlib.sha256(_canonical(self.unsigned_document())).hexdigest()
        if self.fingerprint != expected or approved_fingerprint != expected:
            raise AlwaysReadyPlanError("always_ready_fingerprint_mismatch")
        try:
            expires = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        except ValueError as error:
            raise AlwaysReadyPlanError("always_ready_plan_invalid") from error
        if now.astimezone(timezone.utc) > expires:
            raise AlwaysReadyPlanError("always_ready_plan_expired")


def build_always_ready_plan(
    *,
    now: datetime,
    ttl_seconds: int = 3600,
    port: int = 8000,
    backup_hour: int = 3,
    backup_minute: int = 15,
    retention: int = 14,
) -> AlwaysReadyPlan:
    if now.tzinfo is None or ttl_seconds < 60 or ttl_seconds > 86400:
        raise AlwaysReadyPlanError("always_ready_plan_invalid")
    if not 1 <= port <= 65535 or not 0 <= backup_hour <= 23 or not 0 <= backup_minute <= 59:
        raise AlwaysReadyPlanError("always_ready_plan_invalid")
    if not 2 <= retention <= 90:
        raise AlwaysReadyPlanError("always_ready_plan_invalid")
    created = now.astimezone(timezone.utc)
    expires = datetime.fromtimestamp(created.timestamp() + ttl_seconds, timezone.utc)
    seed = AlwaysReadyPlan(
        created.isoformat().replace("+00:00", "Z"),
        expires.isoformat().replace("+00:00", "Z"),
        port,
        backup_hour,
        backup_minute,
        retention,
        "",
    )
    return replace(
        seed,
        fingerprint=hashlib.sha256(_canonical(seed.unsigned_document())).hexdigest(),
    )


def write_always_ready_plan(path: Path, plan: AlwaysReadyPlan) -> Path:
    destination = path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with destination.open("x", encoding="utf-8") as handle:
            json.dump(plan.document(), handle, separators=(",", ":"), sort_keys=True)
            handle.write("\n")
    except FileExistsError:
        raise AlwaysReadyPlanError("always_ready_plan_exists") from None
    return destination


def load_always_ready_plan(path: Path) -> AlwaysReadyPlan:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        backup = document["backup"]
        plan = AlwaysReadyPlan(
            created_at=document["created_at"],
            expires_at=document["expires_at"],
            port=document["port"],
            backup_hour=backup["hour"],
            backup_minute=backup["minute"],
            retention=backup["retention"],
            fingerprint=document["fingerprint"],
        )
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise AlwaysReadyPlanError("always_ready_plan_invalid") from error
    if document != plan.document():
        raise AlwaysReadyPlanError("always_ready_plan_invalid")
    return plan


__all__ = [
    "AlwaysReadyPlan",
    "AlwaysReadyPlanError",
    "build_always_ready_plan",
    "load_always_ready_plan",
    "write_always_ready_plan",
]
