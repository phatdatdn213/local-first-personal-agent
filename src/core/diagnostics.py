"""Read-only configuration diagnostics; never initialize storage or call tools."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
import sqlite3

import httpx

from src.config.model_baseline import (
    REFERENCE_LOCAL_CHAT_CONTRACT_REVISION,
    REFERENCE_LOCAL_CHAT_MODEL,
)
from src.config.settings import Settings


class CheckStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class DiagnosticCheck:
    name: str
    status: CheckStatus
    detail: str


def inspect_configuration(settings: Settings) -> list[DiagnosticCheck]:
    checks: list[DiagnosticCheck] = []

    python_ok = sys.version_info >= (3, 11)
    checks.append(
        DiagnosticCheck(
            name="python",
            status=CheckStatus.PASS if python_ok else CheckStatus.FAIL,
            detail="Python runtime phù hợp." if python_ok else "Cần Python 3.11 trở lên.",
        )
    )

    if not settings.llm_configured:
        checks.append(
            DiagnosticCheck(
                name="llm",
                status=CheckStatus.FAIL,
                detail="Provider/model chưa được cấu hình an toàn.",
            )
        )
    elif settings.llm_is_local:
        checks.append(
            DiagnosticCheck(
                name="llm",
                status=CheckStatus.PASS,
                detail="Ollama dùng endpoint loopback.",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                name="llm",
                status=CheckStatus.WARN,
                detail="Model remote đã được bật rõ ràng; chỉ dùng dữ liệu được phép rời máy.",
            )
        )

    if settings.llm_is_local:
        baseline_matches = _ollama_model_identity(settings.llm_model) == _ollama_model_identity(
            REFERENCE_LOCAL_CHAT_MODEL
        )
        checks.append(
            DiagnosticCheck(
                name="model_baseline",
                status=CheckStatus.PASS if baseline_matches else CheckStatus.WARN,
                detail=(
                    "Tên model chat khớp baseline tham chiếu từ full run "
                    f"{REFERENCE_LOCAL_CHAT_CONTRACT_REVISION}; check này không "
                    "xác minh model digest hoặc source revision."
                    if baseline_matches
                    else (
                        "Tên model chat khác baseline tham chiếu từ full run r3; "
                        "cần run-level evidence riêng trước workflow quan trọng."
                    )
                ),
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                name="model_baseline",
                status=CheckStatus.WARN,
                detail="Baseline tham chiếu r3 chỉ dành cho model Ollama loopback.",
            )
        )

    if settings.system_prompt_path.is_file():
        checks.append(
            DiagnosticCheck(
                name="system_prompt",
                status=CheckStatus.PASS,
                detail="System prompt có sẵn.",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                name="system_prompt",
                status=CheckStatus.FAIL,
                detail="Thiếu system prompt.",
            )
        )

    if settings.data_dir.exists() and not settings.data_dir.is_dir():
        data_status = CheckStatus.FAIL
        data_detail = "DATA_DIR tồn tại nhưng không phải thư mục."
    elif settings.data_dir.is_dir():
        data_status = CheckStatus.PASS
        data_detail = "Thư mục dữ liệu local có sẵn."
    else:
        data_status = CheckStatus.WARN
        data_detail = "Thư mục dữ liệu sẽ được tạo khi bootstrap."
    checks.append(DiagnosticCheck(name="data_dir", status=data_status, detail=data_detail))

    if settings.api_auth_required and not settings.api_key:
        checks.append(
            DiagnosticCheck(
                name="api_auth",
                status=CheckStatus.WARN,
                detail="API đang fail-closed cho tới khi cấu hình API_KEY.",
            )
        )
    else:
        checks.append(
            DiagnosticCheck(
                name="api_auth",
                status=CheckStatus.PASS,
                detail="Chính sách API phù hợp với cấu hình hiện tại.",
            )
        )

    checks.append(
        DiagnosticCheck(
            name="scheduler_restore",
            status=(CheckStatus.WARN if settings.scheduler_restore_pending else CheckStatus.PASS),
            detail=(
                "Restore task cũ đã bật; cần kiểm tra approval trước khi vận hành."
                if settings.scheduler_restore_pending
                else "Task pending cũ không tự restore."
            ),
        )
    )
    notification_ready = bool(settings.telegram_bot_token and settings.telegram_notify_chat_id)
    checks.append(
        DiagnosticCheck(
            name="scheduler_notification",
            status=(
                CheckStatus.PASS
                if not settings.scheduler_enabled or notification_ready
                else CheckStatus.WARN
            ),
            detail=(
                "Notification channel đã cấu hình hoặc scheduler đang tắt."
                if not settings.scheduler_enabled or notification_ready
                else "Task notification sẽ fail cho tới khi cấu hình Telegram."
            ),
        )
    )
    return checks


def _ollama_model_identity(name: str) -> str:
    """Treat Ollama's implicit default tag and explicit ``:latest`` as identical."""

    return name.removesuffix(":latest")


async def check_local_ollama(settings: Settings) -> DiagnosticCheck:
    """Perform only a loopback model-list request; never send prompt or local data."""

    if not settings.llm_is_local:
        return DiagnosticCheck(
            name="ollama_live",
            status=CheckStatus.FAIL,
            detail="Live check chỉ được phép với Ollama loopback.",
        )
    models_url = settings.ollama_base_url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(
            timeout=5.0,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            response = await client.get(models_url)
            response.raise_for_status()
            payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError("Ollama response must be an object")
        model_items = payload.get("data")
        if not isinstance(model_items, list):
            raise TypeError("Ollama model list must be an array")
        available = {
            _ollama_model_identity(item["id"])
            for item in model_items
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    except (httpx.HTTPError, TypeError, ValueError):
        return DiagnosticCheck(
            name="ollama_live",
            status=CheckStatus.FAIL,
            detail="Không lấy được danh sách model từ Ollama loopback.",
        )

    required = {
        _ollama_model_identity(name)
        for name in (settings.llm_model, settings.embedding_model)
        if name
    }
    missing = required - available
    if missing:
        return DiagnosticCheck(
            name="ollama_live",
            status=CheckStatus.WARN,
            detail="Ollama phản hồi nhưng thiếu ít nhất một model đã cấu hình.",
        )
    return DiagnosticCheck(
        name="ollama_live",
        status=CheckStatus.PASS,
        detail="Ollama và các model đã cấu hình đều sẵn sàng.",
    )


def check_runtime_schema(database: Path) -> DiagnosticCheck:
    """Inspect SQLite integrity and migration ledger without bootstrapping."""

    if not database.is_file() or database.is_symlink():
        return DiagnosticCheck("database_schema", CheckStatus.FAIL, "Không tìm thấy database.")
    try:
        connection = sqlite3.connect(f"file:{database.resolve()}?mode=ro", uri=True)
        integrity = connection.execute("PRAGMA quick_check").fetchone()
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "schema_migrations" in tables:
            connection.execute("SELECT component, version FROM schema_migrations").fetchall()
    except (OSError, sqlite3.Error):
        return DiagnosticCheck(
            "database_schema",
            CheckStatus.FAIL,
            "Database không vượt qua kiểm tra read-only.",
        )
    finally:
        try:
            connection.close()
        except UnboundLocalError:
            pass
    ok = integrity == ("ok",)
    return DiagnosticCheck(
        "database_schema",
        CheckStatus.PASS if ok else CheckStatus.FAIL,
        "Database và migration ledger đọc được." if ok else "SQLite quick_check thất bại.",
    )


def check_backup_freshness(
    backup_dir: Path,
    *,
    now: datetime | None = None,
    max_age_hours: int = 30,
) -> DiagnosticCheck:
    """Inspect only code-owned scheduled archive metadata, never payload."""

    current = now or datetime.now(timezone.utc)
    try:
        candidates = [
            path
            for path in backup_dir.iterdir()
            if path.is_file()
            and not path.is_symlink()
            and path.name.startswith("scheduled-local-")
            and path.suffix == ".tlbackup"
        ]
    except OSError:
        candidates = []
    if not candidates:
        return DiagnosticCheck(
            "backup_freshness",
            CheckStatus.WARN,
            "Chưa có scheduled encrypted backup.",
        )
    try:
        newest = max(path.stat().st_mtime for path in candidates)
        age_seconds = current.timestamp() - newest
    except OSError:
        return DiagnosticCheck(
            "backup_freshness",
            CheckStatus.FAIL,
            "Không đọc được metadata backup.",
        )
    fresh = 0 <= age_seconds <= max_age_hours * 3600
    return DiagnosticCheck(
        "backup_freshness",
        CheckStatus.PASS if fresh else CheckStatus.WARN,
        "Scheduled backup còn mới." if fresh else "Scheduled backup đã quá hạn.",
    )
