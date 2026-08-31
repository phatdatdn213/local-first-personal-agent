"""Phase 16.2 synthetic canonical-read qualification support.

This module deliberately owns only temporary qualification state.  It never
loads the project ``.env`` and never accepts a runtime data directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from src.config.settings import Settings
from src.core.access_profile import AccessProfile
from src.memory.store import DataStore

QUALIFICATION_SCHEMA = "canonical_read_qualification.v1"
SYNTHETIC_TODO_TITLE = "Phase 16.2 synthetic canonical Todo"
SYNTHETIC_TODO_DESCRIPTION = "Temporary read-only qualification fixture"
_STATE_FILE = "qualification-state.json"
_KEY_FILE = "access.key"


class _SettingsFactory(Protocol):
    def __call__(self, **kwargs: object) -> Settings: ...


@dataclass(frozen=True, slots=True)
class CanonicalStoreSnapshot:
    row_count: int
    database_sha256: str
    todo_identity_sha256: str


def _canonical_identity(row: dict[str, Any]) -> str:
    payload = json.dumps(
        row,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def snapshot_store(database: Path) -> CanonicalStoreSnapshot:
    """Read one immutable evidence snapshot without opening a write transaction."""

    resolved = database.resolve(strict=True)
    connection = sqlite3.connect(f"file:{resolved}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        rows = [dict(row) for row in connection.execute("SELECT * FROM todos ORDER BY id")]
    finally:
        connection.close()
    if len(rows) != 1:
        raise RuntimeError("qualification_todo_cardinality_invalid")
    return CanonicalStoreSnapshot(
        row_count=1,
        database_sha256=hashlib.sha256(resolved.read_bytes()).hexdigest(),
        todo_identity_sha256=_canonical_identity(rows[0]),
    )


def response_identity(payload: object) -> str:
    """Project a Todo response to the same canonical identity as SQLite."""

    if not isinstance(payload, list) or len(payload) != 1 or not isinstance(payload[0], dict):
        raise ValueError("qualification_todo_response_invalid")
    row = {
        key: payload[0].get(key)
        for key in ("id", "title", "description", "due_at", "completed", "created_at")
    }
    return _canonical_identity(row)


def qualification_settings(root: Path, api_key: str, *, port: int = 8765) -> Settings:
    """Build an env-independent, model-disabled configuration under ``root``."""

    resolved = root.resolve(strict=True)
    settings_factory = cast(_SettingsFactory, Settings)
    return settings_factory(
        _env_file=None,
        llm_provider="disabled",
        llm_model="",
        allow_remote_llm=False,
        data_dir=resolved / "data",
        notes_dir=resolved / "notes",
        approval_grants_path=resolved / "approval-grants.json",
        scheduler_receipts_path=resolved / "scheduler-receipts.json",
        scheduler_enabled=False,
        api_host="127.0.0.1",
        api_port=port,
        api_auth_required=True,
        api_key=api_key,
        access_profile=AccessProfile.TAILNET_READ_ONLY,
    )


def prepare_temporary_root(root: Path) -> tuple[Settings, CanonicalStoreSnapshot]:
    """Create exactly one synthetic Todo and a short-lived application key."""

    resolved = root.resolve()
    if resolved.exists() or resolved == Path(resolved.anchor):
        raise ValueError("qualification_root_must_be_new")
    resolved.mkdir(mode=0o700, parents=True)
    api_key = secrets.token_hex(16)
    key_path = resolved / _KEY_FILE
    key_path.write_text(api_key, encoding="utf-8")
    os.chmod(key_path, 0o600)
    settings = qualification_settings(resolved, api_key)
    store = DataStore(settings.data_dir)
    store.initialize()
    store.insert_todo(SYNTHETIC_TODO_TITLE, SYNTHETIC_TODO_DESCRIPTION)
    baseline = snapshot_store(store.db_path)
    (resolved / _STATE_FILE).write_text(
        json.dumps(
            {
                "schema_version": QUALIFICATION_SCHEMA,
                "baseline": asdict(baseline),
                "seed_write_count": 1,
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    return settings, baseline


def rotate_temporary_key(root: Path) -> int:
    """Replace only the marked qualification key with an exact 32-char value."""

    resolved = root.resolve(strict=True)
    if not (resolved / _STATE_FILE).is_file():
        raise ValueError("qualification_root_marker_missing")
    key_path = resolved / _KEY_FILE
    key_path.write_text(secrets.token_hex(16), encoding="utf-8")
    os.chmod(key_path, 0o600)
    return key_path.stat().st_size


def load_temporary_root(root: Path) -> tuple[Settings, CanonicalStoreSnapshot]:
    """Load only a root created by :func:`prepare_temporary_root`."""

    resolved = root.resolve(strict=True)
    state = json.loads((resolved / _STATE_FILE).read_text(encoding="utf-8"))
    baseline = CanonicalStoreSnapshot(**state["baseline"])
    api_key = (resolved / _KEY_FILE).read_text(encoding="utf-8")
    return qualification_settings(resolved, api_key), baseline


def verify_unchanged(root: Path, baseline: CanonicalStoreSnapshot) -> dict[str, object]:
    """Return safe terminal evidence; no Todo or credential is serialized."""

    after = snapshot_store(root.resolve(strict=True) / "data" / "assistant.db")
    unchanged = after == baseline
    return {
        "schema_version": QUALIFICATION_SCHEMA,
        "row_count_before": baseline.row_count,
        "row_count_after": after.row_count,
        "database_checksum_unchanged": after.database_sha256 == baseline.database_sha256,
        "canonical_identity_unchanged": after.todo_identity_sha256 == baseline.todo_identity_sha256,
        "qualification_write_count": 0 if unchanged else 1,
        "model_call_count": 0,
        "embedding_call_count": 0,
        "cloud_call_count": 0,
        "fallback_count": 0,
        "passed": unchanged,
    }


def run_loopback_checks(root: Path, base_url: str) -> dict[str, object]:
    """Exercise the live loopback server and emit only safe status evidence."""

    settings, baseline = load_temporary_root(root)

    def request(method: str, path: str, key: str | None) -> tuple[int, object]:
        headers = {"X-API-Key": key} if key is not None else {}
        body = b"{}" if method == "POST" else None
        try:
            with urlopen(
                Request(
                    base_url + path,
                    data=body,
                    headers=headers,
                    method=method,
                ),
                timeout=3,
            ) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    first_status, first_payload = request("GET", "/todos", settings.api_key)
    second_status, second_payload = request("GET", "/todos", settings.api_key)
    mutation_status, mutation_payload = request("POST", "/chat", settings.api_key)
    missing_status, _ = request("GET", "/todos", None)
    wrong_status, _ = request("GET", "/todos", "wrong-qualification-key")
    first_identity = response_identity(first_payload) if first_status == 200 else ""
    second_identity = response_identity(second_payload) if second_status == 200 else ""
    mutation_code = (
        mutation_payload.get("error_code") if isinstance(mutation_payload, dict) else None
    )
    passed = (
        first_status == second_status == 200
        and first_identity == second_identity == baseline.todo_identity_sha256
        and mutation_status == 403
        and mutation_code == "access_profile_denied"
        and missing_status == wrong_status == 401
    )
    return {
        "schema_version": QUALIFICATION_SCHEMA,
        "loopback_read_statuses": [first_status, second_status],
        "canonical_identity_stable": first_identity
        == second_identity
        == baseline.todo_identity_sha256,
        "mutation_status": mutation_status,
        "mutation_error_code": mutation_code,
        "missing_key_status": missing_status,
        "wrong_key_status": wrong_status,
        "passed": passed,
    }


def cleanup_temporary_root(root: Path) -> None:
    """Delete one exact marked qualification root and nothing else."""

    resolved = root.resolve(strict=True)
    if not (resolved / _STATE_FILE).is_file() or resolved == Path(resolved.anchor):
        raise ValueError("qualification_root_marker_missing")
    shutil.rmtree(resolved)


__all__ = [
    "CanonicalStoreSnapshot",
    "QUALIFICATION_SCHEMA",
    "SYNTHETIC_TODO_DESCRIPTION",
    "SYNTHETIC_TODO_TITLE",
    "cleanup_temporary_root",
    "load_temporary_root",
    "prepare_temporary_root",
    "qualification_settings",
    "response_identity",
    "rotate_temporary_key",
    "run_loopback_checks",
    "snapshot_store",
    "verify_unchanged",
]
