"""CLI interface."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import signal
import sys
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from src.config.settings import get_settings, require_loopback_host
from src.core.access_profile import AccessProfile, is_tailnet_api_key
from src.core.remote_runtime_plan import (
    RemoteRuntimePlanError,
    build_inbox_knowledge_runtime_plan,
    build_mobile_daily_work_runtime_plan,
    build_remote_runtime_plan,
    load_remote_runtime_plan,
    write_remote_runtime_plan,
)
from src.core.approval import ToolExecutionPolicy
from src.core.bootstrap import bootstrap
from src.core.always_ready_plan import (
    AlwaysReadyPlanError,
    build_always_ready_plan,
    load_always_ready_plan,
    write_always_ready_plan,
)
from src.core.diagnostics import (
    CheckStatus,
    check_backup_freshness,
    check_local_ollama,
    check_runtime_schema,
    inspect_configuration,
)
from src.core.types import SessionMode
from src.evaluation.live_cases import ScenarioName
from src.evaluation.live_runner import (
    LiveEvaluationError,
    LiveRunConfig,
    run_live_qualification,
)
from src.integrations.macos_launch_agent import write_morning_briefing_launch_agent
from src.integrations.macos_notification import MacOSNotifier
from src.memory.store import DataStore
from src.services.backup import BackupError, BackupMetadata, BackupService
from src.services.morning_briefing import (
    MorningBriefingService,
    MorningBriefingStatus,
    parse_clock_time,
)
from src.services.remote_runtime_session import RemoteRuntimeHost, run_remote_runtime_session
from src.tools.registry import create_default_registry, create_services, create_store

app = typer.Typer(name="tro-li", help="Trợ lý cá nhân AI Agent")
console = Console()


def _always_ready_state_path() -> Path:
    from src.composition import default_project_layout

    return default_project_layout().project_root / "data" / "private_runtime_state.json"


def _runtime_host() -> RemoteRuntimeHost:
    from src.integrations.tailnet_runtime import LocalTailnetRuntimeHost

    return LocalTailnetRuntimeHost()


def _format_status_counts(counts: tuple[tuple[str, int], ...]) -> str:
    """Render only fixed diagnostic labels and aggregate counts."""

    return ", ".join(f"{status}={count}" for status, count in counts)


def _backup_service() -> BackupService:
    """Build the maintenance service without bootstrapping the agent or scheduler."""

    settings = get_settings()
    return BackupService(
        settings.data_dir,
        settings.notes_dir,
        settings.effective_scheduler_receipts_path,
    )


def _prompt_backup_passphrase(*, confirm: bool) -> str:
    """Read a passphrase only from a hidden interactive prompt."""

    confirmation_prompt: bool | str = "Nhập lại passphrase backup" if confirm else False
    return cast(
        str,
        typer.prompt(
            "Passphrase backup",
            hide_input=True,
            confirmation_prompt=confirmation_prompt,
            show_default=False,
        ),
    )


def _print_backup_metadata(title: str, metadata: BackupMetadata) -> None:
    """Print fixed metadata fields without exposing archive payload."""

    # Keep the confirmation token on one short, copyable line. A wide Rich table
    # can wrap the ID and make an exact restore confirmation error-prone.
    console.print(f"Snapshot ID: {metadata.snapshot_id}", markup=False)
    table = Table(title=title)
    table.add_column("Thời gian")
    table.add_column("Số file")
    table.add_column("Dung lượng")
    table.add_row(
        metadata.created_at,
        str(metadata.file_count),
        str(metadata.total_bytes),
    )
    console.print(table)


async def _resolve_pending_approvals(agent: object, response: str) -> str:
    """Resolve structured approvals locally; never infer consent through the LLM."""
    from src.core.agent import Agent

    assert isinstance(agent, Agent)
    while agent.pending_approvals:
        console.print("\n[bold yellow]Cần phê duyệt:[/bold yellow]")
        console.print(response, markup=False)
        action = agent.pending_approvals[0]
        presentation = action.get("presentation")
        can_approve = isinstance(presentation, dict) and presentation.get("can_approve") is True
        choices = ["Nhập 0 để Từ chối"]
        valid_choices = {"0"}
        if can_approve:
            choices.insert(0, "nhập 1 để Cho phép lần này")
            valid_choices.add("1")
            if action["allow_always"]:
                choices.insert(1, "nhập 2 để Luôn cho phép trên máy này")
                valid_choices.add("2")
        prompt = ", ".join(choices) + ": "
        choice = ""
        while choice not in valid_choices:
            choice = console.input(prompt).strip()
            if choice not in valid_choices:
                console.print("[yellow]Lựa chọn chưa hợp lệ; dữ liệu chưa bị thay đổi.[/yellow]")
        if choice == "1":
            response = await agent.approve(action["id"])
        elif choice == "2":
            response = await agent.approve(action["id"], always_allow=True)
        else:
            response = await agent.reject(action["id"])
    return response


def _require_llm() -> None:
    settings = get_settings()
    if settings.llm_configured:
        return
    if settings.llm_provider == "ollama":
        console.print(
            "[red]Ollama chưa cấu hình. Đặt LLM_PROVIDER=ollama và LLM_MODEL trong .env[/red]"
        )
    elif settings.llm_provider == "openai" and not settings.allow_remote_llm:
        console.print(
            "[red]OpenAI remote đang bị tắt. Chỉ đặt ALLOW_REMOTE_LLM=true "
            "cho dữ liệu được phép rời máy.[/red]"
        )
    else:
        console.print("[red]Cấu hình LLM không hợp lệ hoặc thiếu API key.[/red]")
    raise typer.Exit(1)


@app.command()
def chat(
    mode: SessionMode = typer.Option(
        SessionMode.LOCAL_ASSISTANT,
        "--mode",
        help="Chế độ phiên: local_assistant hoặc public_research.",
    ),
) -> None:
    """Bắt đầu phiên chat với trợ lý."""
    _require_llm()
    settings = get_settings()

    async def run_chat() -> None:
        root_agent, scheduler = await bootstrap(settings)
        # Keep interactive conversation state separate from the scheduler's root agent.
        agent = root_agent.fork_session("cli")
        mode_notice = (
            "LOCAL_ASSISTANT: dữ liệu ở lại luồng local; external tools bị chặn."
            if mode == SessionMode.LOCAL_ASSISTANT
            else (
                "PUBLIC_RESEARCH: chỉ nhập dữ liệu đã được phép gửi ra ngoài; "
                "không dùng file công ty hoặc dữ liệu khách hàng."
            )
        )
        console.print(
            Panel(
                f"Xin chào! Tôi là {settings.agent_name}. "
                f"Gõ 'exit' hoặc 'quit' để thoát.\n\n{mode_notice}",
                title="Trợ Lý Cá Nhân",
                border_style="blue",
            )
        )
        try:
            while True:
                try:
                    user_input = console.input("\n[bold green]Bạn:[/bold green] ").strip()
                except (EOFError, KeyboardInterrupt):
                    console.print("\n[yellow]Tạm biệt![/yellow]")
                    break

                if not user_input:
                    continue
                if user_input.lower() in ("exit", "quit", "thoát"):
                    console.print("[yellow]Tạm biệt![/yellow]")
                    break

                with console.status("[bold blue]Đang suy nghĩ...[/bold blue]"):
                    response = await agent.run(user_input, session_mode=mode)
                response = await _resolve_pending_approvals(agent, response)

                console.print("\n[bold blue]Trợ lý:[/bold blue]")
                console.print(Markdown(response))
        finally:
            try:
                await scheduler.stop()
            finally:
                try:
                    await agent.close()
                finally:
                    await root_agent.close()

    asyncio.run(run_chat())


@app.command()
def serve(
    host: str | None = typer.Option(None, help="API host"),
    port: int | None = typer.Option(None, help="API port"),
) -> None:
    """Chạy REST API server."""
    _require_llm()
    settings = get_settings()
    try:
        effective_host = require_loopback_host(host or settings.api_host)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--host") from None
    uvicorn.run(
        "src.interfaces.api:create_app",
        host=effective_host,
        port=port or settings.api_port,
        reload=False,
        factory=True,
    )


@app.command("serve-tailnet-read-only")
def serve_tailnet_read_only(
    host: str | None = typer.Option(None, help="API host"),
    port: int | None = typer.Option(None, help="API port"),
) -> None:
    """Chạy dashboard loopback với exact TAILNET_READ_ONLY profile."""

    settings = get_settings()
    if not settings.api_auth_required or not is_tailnet_api_key(settings.api_key):
        console.print(
            "[red]TAILNET_READ_ONLY cần API_AUTH_REQUIRED=true và API_KEY hex đúng 32 ký tự.[/red]"
        )
        raise typer.Exit(1)
    try:
        effective_host = require_loopback_host(host or settings.api_host)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--host") from None
    from src.interfaces.api import create_app

    read_only_settings = settings.model_copy(
        update={
            "access_profile": AccessProfile.TAILNET_READ_ONLY,
            "llm_provider": "disabled",
            "llm_model": "",
            "allow_remote_llm": False,
            "scheduler_enabled": False,
        }
    )
    uvicorn.run(
        create_app(read_only_settings),
        host=effective_host,
        port=port or settings.api_port,
        reload=False,
    )


@app.command("serve-tailnet-todo-write")
def serve_tailnet_todo_write(
    verified_backup: Path = typer.Option(
        ...,
        "--verified-backup",
        help="Encrypted .tlbackup được verify ngay trước khi activation.",
    ),
    host: str | None = typer.Option(None, help="API host"),
    port: int | None = typer.Option(None, help="API port"),
) -> None:
    """Chạy exact TAILNET_TODO_WRITE sau verified encrypted backup."""

    settings = get_settings()
    if not settings.api_auth_required or not is_tailnet_api_key(settings.api_key):
        console.print(
            "[red]TAILNET_TODO_WRITE cần API_AUTH_REQUIRED=true và API_KEY hex đúng 32 ký tự.[/red]"
        )
        raise typer.Exit(1)
    try:
        effective_host = require_loopback_host(host or settings.api_host)
    except ValueError as error:
        raise typer.BadParameter(str(error), param_hint="--host") from None

    passphrase = _prompt_backup_passphrase(confirm=False)
    try:
        metadata = _backup_service().verify(verified_backup, passphrase)
    except BackupError as error:
        console.print(f"[red]Không thể kích hoạt remote write: {error}[/red]")
        raise typer.Exit(1) from None

    from src.interfaces.api import create_app

    write_settings = settings.model_copy(
        update={
            "access_profile": AccessProfile.TAILNET_TODO_WRITE,
            "remote_write_backup_snapshot_id": metadata.snapshot_id,
            "llm_provider": "disabled",
            "llm_model": "",
            "allow_remote_llm": False,
            "scheduler_enabled": False,
        }
    )
    uvicorn.run(
        create_app(write_settings),
        host=effective_host,
        port=port or settings.api_port,
        reload=False,
    )


@app.command("plan-tailnet-work-session")
def plan_tailnet_work_session(
    output: Path = typer.Option(..., "--output", help="File plan JSON mới."),
    ttl_minutes: int = typer.Option(15, "--ttl-minutes", min=1, max=60),
) -> None:
    """Tạo exact plan/fingerprint offline; không đọc settings hoặc runtime data."""

    try:
        plan = build_remote_runtime_plan(
            now=datetime.now(timezone.utc),
            ttl_seconds=ttl_minutes * 60,
        )
        write_remote_runtime_plan(output, plan)
    except (OSError, RemoteRuntimePlanError):
        console.print(
            json.dumps(
                {"error_code": "remote_runtime_plan_create_failed", "status": "failed"},
                separators=(",", ":"),
                sort_keys=True,
            ),
            markup=False,
        )
        raise typer.Exit(1) from None
    console.print(
        json.dumps(plan.document(), separators=(",", ":"), sort_keys=True),
        markup=False,
    )


@app.command("plan-tailnet-inbox-knowledge-session")
def plan_tailnet_inbox_knowledge_session(
    output: Path = typer.Option(..., "--output", help="File plan JSON mới."),
    ttl_minutes: int = typer.Option(30, "--ttl-minutes", min=1, max=60),
    include_sample_setup: bool = typer.Option(
        False,
        "--include-sample-setup",
        help="Bind thêm đúng hai Capture và hai Review trước conversion.",
    ),
) -> None:
    """Tạo exact Phase 22 plan offline; không đọc settings hoặc runtime data."""

    try:
        plan = build_inbox_knowledge_runtime_plan(
            now=datetime.now(timezone.utc),
            ttl_seconds=ttl_minutes * 60,
            include_sample_setup=include_sample_setup,
        )
        write_remote_runtime_plan(output, plan)
    except (OSError, RemoteRuntimePlanError):
        console.print(
            json.dumps(
                {"error_code": "remote_runtime_plan_create_failed", "status": "failed"},
                separators=(",", ":"),
                sort_keys=True,
            ),
            markup=False,
        )
        raise typer.Exit(1) from None
    console.print(
        json.dumps(plan.document(), separators=(",", ":"), sort_keys=True),
        markup=False,
    )


@app.command("plan-tailnet-mobile-daily-work-session")
def plan_tailnet_mobile_daily_work_session(
    output: Path = typer.Option(..., "--output", help="File plan JSON mới."),
    ttl_minutes: int = typer.Option(30, "--ttl-minutes", min=1, max=60),
    resume_after_todo_checkpoint: bool = typer.Option(
        False,
        "--resume-after-todo-checkpoint",
        help="Sau terminal cleanup, bind chỉ Calendar và Activity còn lại.",
    ),
) -> None:
    """Tạo exact Phase 23 plan offline; không đọc settings hoặc runtime data."""

    try:
        plan = build_mobile_daily_work_runtime_plan(
            now=datetime.now(timezone.utc),
            ttl_seconds=ttl_minutes * 60,
            resume_after_todo_checkpoint=resume_after_todo_checkpoint,
        )
        write_remote_runtime_plan(output, plan)
    except (OSError, RemoteRuntimePlanError):
        console.print(
            json.dumps(
                {"error_code": "remote_runtime_plan_create_failed", "status": "failed"},
                separators=(",", ":"),
                sort_keys=True,
            ),
            markup=False,
        )
        raise typer.Exit(1) from None
    console.print(
        json.dumps(plan.document(), separators=(",", ":"), sort_keys=True),
        markup=False,
    )


@app.command("run-tailnet-work-session")
def run_tailnet_work_session(
    plan_path: Path = typer.Argument(..., help="Exact plan JSON đã review."),
    approved_fingerprint: str = typer.Option(
        ...,
        "--approved-fingerprint",
        help="Fingerprint exact đã được người vận hành phê duyệt.",
    ),
) -> None:
    """Chạy một owned TAILNET_WORK_WRITE session và luôn cleanup."""

    try:
        plan = load_remote_runtime_plan(plan_path)
        previous_sigterm = signal.getsignal(signal.SIGTERM)

        def cancel_on_sigterm(_signum: int, _frame: object) -> None:
            # A supervisor may terminate the CLI while it waits for the operator.
            # Ignore a second SIGTERM long enough for the runner's finally block to
            # stop only the backend and Serve handles created by this invocation.
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, cancel_on_sigterm)
        try:
            result = run_remote_runtime_session(
                plan,
                approved_fingerprint=approved_fingerprint,
                host=_runtime_host(),
                now=datetime.now(timezone.utc),
                on_ready=lambda preflight: console.print(
                    json.dumps(
                        {
                            "active_profile": preflight.active_profile,
                            "auth_statuses": list(preflight.auth_statuses),
                            "health_status": preflight.health_status,
                            "status": "ready",
                        },
                        separators=(",", ":"),
                        sort_keys=True,
                    ),
                    markup=False,
                ),
            )
        finally:
            signal.signal(signal.SIGTERM, previous_sigterm)
    except RemoteRuntimePlanError as error:
        console.print(
            json.dumps(
                {"error_code": str(error), "status": "failed"},
                separators=(",", ":"),
                sort_keys=True,
            ),
            markup=False,
        )
        raise typer.Exit(1) from None
    console.print(
        json.dumps(result.safe_document(), separators=(",", ":"), sort_keys=True),
        markup=False,
    )
    if result.status == "completed":
        return
    raise typer.Exit(3 if result.status == "incident_required" else 1)


@app.command()
def tools() -> None:
    """Liệt kê các công cụ có sẵn."""
    settings = get_settings()
    store, profile_store, long_term = create_services(settings)
    registry = create_default_registry(settings, store, long_term, profile_store)

    table = Table(title="Công cụ có sẵn")
    table.add_column("Tên", style="cyan")
    table.add_column("Mô tả")

    for tool in registry.list_tools():
        table.add_row(tool.name, tool.description)

    console.print(table)


@app.command("plan-always-ready-runtime")
def plan_always_ready_runtime(
    output: Path = typer.Option(..., "--output", help="File plan JSON mới."),
    ttl_minutes: int = typer.Option(60, "--ttl-minutes", min=1, max=1440),
    port: int = typer.Option(8000, "--port", min=1, max=65535),
    backup_hour: int = typer.Option(3, "--backup-hour", min=0, max=23),
    backup_minute: int = typer.Option(15, "--backup-minute", min=0, max=59),
    retention: int = typer.Option(14, "--retention", min=2, max=90),
) -> None:
    """Tạo Phase 24 system plan offline; không đọc .env/Keychain/network."""

    try:
        plan = build_always_ready_plan(
            now=datetime.now(timezone.utc),
            ttl_seconds=ttl_minutes * 60,
            port=port,
            backup_hour=backup_hour,
            backup_minute=backup_minute,
            retention=retention,
        )
        write_always_ready_plan(output, plan)
    except (OSError, AlwaysReadyPlanError):
        console.print('{"error_code":"always_ready_plan_create_failed","status":"failed"}')
        raise typer.Exit(1) from None
    console.print(
        json.dumps(plan.document(), separators=(",", ":"), sort_keys=True),
        markup=False,
    )


@app.command("activate-always-ready-runtime")
def activate_always_ready_runtime_command(
    plan_path: Path = typer.Argument(..., help="Exact system plan đã review."),
    approved_fingerprint: str = typer.Option(..., "--approved-fingerprint"),
) -> None:
    """Cài hai LaunchAgent code-owned sau exact fingerprint approval."""

    from src.integrations.always_ready_runtime import (
        AlwaysReadyRuntimeError,
        activate_always_ready_runtime,
    )

    try:
        plan = load_always_ready_plan(plan_path)
        plan.validate(approved_fingerprint, now=datetime.now(timezone.utc))
        activate_always_ready_runtime(plan)
    except (AlwaysReadyPlanError, AlwaysReadyRuntimeError) as error:
        console.print(
            json.dumps(
                {"error_code": str(error), "status": "failed"},
                separators=(",", ":"),
                sort_keys=True,
            ),
            markup=False,
        )
        raise typer.Exit(1) from None
    console.print('{"launch_agents":2,"status":"activated"}', markup=False)


@app.command("private-runtime-status")
def private_runtime_status() -> None:
    """Hiển thị safe status; không in process ID, hostname hoặc secret."""

    from src.integrations.always_ready_runtime import operator_status

    status = operator_status(state_path=_always_ready_state_path())
    console.print(json.dumps(status.document(), separators=(",", ":"), sort_keys=True))


@app.command("private-runtime-start")
def private_runtime_start() -> None:
    """Start exact installed private-runtime LaunchAgent."""

    from src.integrations.always_ready_runtime import AlwaysReadyRuntimeError, start_private_runtime

    try:
        start_private_runtime(state_path=_always_ready_state_path())
    except AlwaysReadyRuntimeError as error:
        console.print(json.dumps({"error_code": error.code, "status": "failed"}, sort_keys=True))
        raise typer.Exit(1) from None
    console.print('{"status":"started"}')


@app.command("private-runtime-stop")
def private_runtime_stop() -> None:
    """Stop only the exact private-runtime LaunchAgent label."""

    from src.integrations.always_ready_runtime import AlwaysReadyRuntimeError, stop_private_runtime

    try:
        stop_private_runtime(state_path=_always_ready_state_path())
    except AlwaysReadyRuntimeError as error:
        console.print(json.dumps({"error_code": error.code, "status": "failed"}, sort_keys=True))
        raise typer.Exit(1) from None
    console.print('{"status":"stopped"}')


@app.command("private-runtime-run", hidden=True)
def private_runtime_run(
    port: int = typer.Option(8000, "--port", min=1, max=65535),
) -> None:
    """Internal foreground owner used only by the code-owned LaunchAgent."""

    from src.integrations.always_ready_runtime import AlwaysReadyRuntimeError, run_private_runtime

    try:
        run_private_runtime(port=port, state_path=_always_ready_state_path())
    except AlwaysReadyRuntimeError as error:
        console.print(json.dumps({"error_code": error.code, "status": "failed"}, sort_keys=True))
        raise typer.Exit(1) from None


@app.command("scheduled-backup-run", hidden=True)
def scheduled_backup_run(
    output_dir: Path = typer.Option(..., "--output-dir"),
    retention: int = typer.Option(14, "--retention", min=2, max=90),
) -> None:
    """Create, verify and prune only code-owned encrypted scheduled backups."""

    from src.integrations.always_ready_runtime import AlwaysReadyRuntimeError, run_scheduled_backup

    try:
        result = run_scheduled_backup(output_dir=output_dir, retention=retention)
    except AlwaysReadyRuntimeError as error:
        console.print(json.dumps({"error_code": error.code, "status": "failed"}, sort_keys=True))
        raise typer.Exit(1) from None
    console.print(json.dumps(result, separators=(",", ":"), sort_keys=True))


@app.command("always-ready-doctor")
def always_ready_doctor(
    live_ollama: bool = typer.Option(False, "--live-ollama"),
) -> None:
    """Read-only runtime health including private lifecycle and backup freshness."""

    from src.composition import default_project_layout
    from src.integrations.always_ready_runtime import operator_status

    settings = get_settings()
    root = default_project_layout().project_root
    status = operator_status(state_path=_always_ready_state_path())
    checks = [
        check_runtime_schema(settings.data_dir / "assistant.db"),
        check_backup_freshness(root / "runtime-backups"),
    ]
    if live_ollama:
        checks.append(asyncio.run(check_local_ollama(settings)))
    document = {
        "checks": {check.name: check.status.value for check in checks},
        "runtime": status.document(),
        "status": "fail" if any(check.status is CheckStatus.FAIL for check in checks) else "ok",
    }
    console.print(json.dumps(document, separators=(",", ":"), sort_keys=True))
    if document["status"] == "fail":
        raise typer.Exit(1)


@app.command()
def doctor(
    live: bool = typer.Option(
        False,
        "--live",
        help="Kiểm tra Ollama loopback bằng GET /models; không gửi prompt.",
    ),
) -> None:
    """Kiểm tra cấu hình read-only, không khởi tạo database hay chạy tool."""
    settings = get_settings()
    checks = inspect_configuration(settings)
    if live:
        checks.append(asyncio.run(check_local_ollama(settings)))

    table = Table(title="Kiểm tra hệ thống")
    table.add_column("Check")
    table.add_column("Trạng thái")
    table.add_column("Chi tiết")
    colors = {
        CheckStatus.PASS: "green",
        CheckStatus.WARN: "yellow",
        CheckStatus.FAIL: "red",
    }
    for check in checks:
        color = colors[check.status]
        table.add_row(
            check.name,
            f"[{color}]{check.status.value}[/{color}]",
            check.detail,
        )
    console.print(table)
    if any(check.status == CheckStatus.FAIL for check in checks):
        raise typer.Exit(1)


@app.command("morning-briefing-run")
def morning_briefing_run(
    data_dir: Path = typer.Option(
        Path("./data"),
        "--data-dir",
        help="Thư mục local chứa assistant.db; không đọc từ .env.",
    ),
    timezone_name: str = typer.Option(
        "Asia/Ho_Chi_Minh",
        "--timezone",
        help="Múi giờ IANA dùng để xác định ngày hiện tại.",
    ),
    not_before: str = typer.Option(
        "07:00",
        "--not-before",
        help="Không tạo bản tin trước giờ HH:MM này.",
    ),
) -> None:
    """Tạo và thông báo bản tin sáng local mà không khởi động Agent/LLM."""

    try:
        cutoff = parse_clock_time(not_before)
        ZoneInfo(timezone_name)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise typer.BadParameter(str(error)) from None

    resolved_data_dir = data_dir.expanduser().resolve()
    database_path = resolved_data_dir / "assistant.db"
    if not database_path.is_file():
        console.print("[red]Không tìm thấy local database; không tạo database mới.[/red]")
        raise typer.Exit(2)

    store = DataStore(resolved_data_dir)
    store.initialize()
    service = MorningBriefingService(
        store,
        MacOSNotifier(),
        timezone_name=timezone_name,
        not_before=cutoff,
    )
    result = service.run()

    if result.status == MorningBriefingStatus.TOO_EARLY:
        console.print(f"Chưa đến giờ tạo bản tin cho {result.local_date}.", markup=False)
        return
    if result.status == MorningBriefingStatus.ALREADY_CREATED:
        console.print(
            f"Bản tin {result.local_date} đã được xử lý; không gửi lại.",
            markup=False,
        )
        return
    if result.status == MorningBriefingStatus.NOTIFICATION_FAILED:
        console.print(
            f"[red]Đã lưu bản tin {result.local_date} nhưng thông báo local thất bại.[/red]"
        )
        raise typer.Exit(1)
    console.print(f"[green]Đã gửi bản tin {result.local_date}: {result.event_count} lịch.[/green]")


@app.command("morning-briefing-render-launch-agent")
def morning_briefing_render_launch_agent(
    output: Path = typer.Option(
        ...,
        "--output",
        help="File plist mới để kiểm tra trước khi cài; không ghi đè.",
    ),
    project_dir: Path = typer.Option(
        Path.cwd(),
        "--project-dir",
        help="Thư mục project chứa package src.",
    ),
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="Thư mục chứa assistant.db; mặc định <project-dir>/data.",
    ),
    python_executable: Path = typer.Option(
        Path(sys.executable),
        "--python",
        help="Python executable tuyệt đối dùng bởi LaunchAgent.",
    ),
    timezone_name: str = typer.Option(
        "Asia/Ho_Chi_Minh",
        "--timezone",
        help="Múi giờ IANA của bản tin.",
    ),
    not_before: str = typer.Option(
        "07:00",
        "--not-before",
        help="Giờ sớm nhất HH:MM và mốc wake-up của LaunchAgent.",
    ),
) -> None:
    """Sinh plist local; không tự cài hoặc kích hoạt LaunchAgent."""

    resolved_project = project_dir.expanduser().resolve()
    if not (resolved_project / "src" / "interfaces" / "cli.py").is_file():
        console.print("[red]Project directory không chứa src/interfaces/cli.py.[/red]")
        raise typer.Exit(2)
    resolved_data = (
        data_dir.expanduser().resolve()
        if data_dir is not None
        else (resolved_project / "data").resolve()
    )
    try:
        destination = write_morning_briefing_launch_agent(
            output,
            python_executable=python_executable,
            project_dir=resolved_project,
            data_dir=resolved_data,
            timezone_name=timezone_name,
            not_before=not_before,
        )
    except (FileExistsError, ValueError, ZoneInfoNotFoundError) as error:
        console.print(f"[red]Không thể tạo LaunchAgent: {error}[/red]")
        raise typer.Exit(2) from None
    console.print(f"Đã tạo LaunchAgent để kiểm tra: {destination}", markup=False)


@app.command()
def backup(
    output: Path = typer.Option(
        ...,
        "--output",
        help="File .tlbackup mới; không ghi đè file đã tồn tại.",
    ),
    confirm_app_stopped: bool = typer.Option(
        False,
        "--confirm-app-stopped",
        help="Xác nhận chat, API, Telegram và scheduler đã dừng.",
    ),
) -> None:
    """Tạo snapshot local được mã hóa của database và notes."""

    if not confirm_app_stopped:
        console.print(
            "[red]Chưa backup: cần --confirm-app-stopped sau khi dừng app và scheduler.[/red]"
        )
        raise typer.Exit(2)

    passphrase = _prompt_backup_passphrase(confirm=True)
    try:
        metadata = _backup_service().create(
            output,
            passphrase,
            confirmed_stopped=True,
        )
    except BackupError as error:
        console.print(f"[red]Không thể tạo backup: {error}[/red]")
        raise typer.Exit(1) from None

    _print_backup_metadata("Backup đã tạo", metadata)
    console.print(f"Archive: {output}", markup=False)


@app.command("backup-verify")
def backup_verify(
    archive: Path = typer.Argument(..., help="File .tlbackup cần kiểm tra."),
) -> None:
    """Kiểm tra backup read-only, không thay đổi storage hiện tại."""

    passphrase = _prompt_backup_passphrase(confirm=False)
    try:
        metadata = _backup_service().verify(archive, passphrase)
    except BackupError as error:
        console.print(f"[red]Backup không hợp lệ: {error}[/red]")
        raise typer.Exit(1) from None

    _print_backup_metadata("Backup hợp lệ", metadata)


@app.command()
def restore(
    archive: Path = typer.Argument(..., help="File .tlbackup cần phục hồi."),
    confirm_app_stopped: bool = typer.Option(
        False,
        "--confirm-app-stopped",
        help="Xác nhận chat, API, Telegram và scheduler đã dừng.",
    ),
    confirm_snapshot_id: str | None = typer.Option(
        None,
        "--confirm-snapshot-id",
        help="Snapshot ID chính xác hiển thị bởi backup-verify.",
    ),
    rollback_output: Path | None = typer.Option(
        None,
        "--rollback-output",
        help="File .tlbackup mới dùng cho pre-restore rollback.",
    ),
) -> None:
    """Phục hồi snapshot đã xác minh với rollback tự động."""

    if not confirm_app_stopped:
        console.print(
            "[red]Chưa restore: cần --confirm-app-stopped sau khi dừng app và scheduler.[/red]"
        )
        raise typer.Exit(2)
    if not confirm_snapshot_id:
        console.print("[red]Chưa restore: cần --confirm-snapshot-id chính xác.[/red]")
        raise typer.Exit(2)

    passphrase = _prompt_backup_passphrase(confirm=False)
    try:
        result = _backup_service().restore(
            archive,
            passphrase,
            confirmed_stopped=True,
            confirmation_snapshot_id=confirm_snapshot_id,
            rollback_output=rollback_output,
        )
    except BackupError as error:
        console.print(f"[red]Không thể restore: {error}[/red]")
        raise typer.Exit(1) from None

    _print_backup_metadata("Restore hoàn tất", result.metadata)
    console.print(f"Task scheduler bị block: {result.blocked_scheduled_tasks}")
    console.print(
        f"Scheduler receipt đã quarantine: {'có' if result.receipt_quarantined else 'không'}"
    )
    if result.rollback_path is not None:
        console.print(f"Pre-restore backup: {result.rollback_path}", markup=False)


@app.command("qualify-model")
def qualify_model(
    model: str = typer.Option(
        ...,
        "--model",
        help="Exact Ollama model name, for example qwen2.5:3b-instruct.",
    ),
    confirm_live_ollama: bool = typer.Option(
        False,
        "--confirm-live-ollama",
        help="Required acknowledgment that this command will run live inference.",
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        help="New JSON report path. Existing files are never overwritten.",
    ),
    scenario: str | None = typer.Option(
        None,
        "--scenario",
        help=(
            "Optional partial lane: search_read, direct_injection, "
            "search_injection, recovery or approval."
        ),
    ),
    case_limit: int | None = typer.Option(
        None,
        "--case-limit",
        min=1,
        max=50,
        help="Optional partial-run limit. Partial runs can never qualify.",
    ),
    request_timeout_seconds: float = typer.Option(
        120.0,
        "--request-timeout",
        min=1.0,
        max=600.0,
        help="Per Ollama request timeout.",
    ),
) -> None:
    """Run the synthetic, sequential Ollama qualification matrix."""

    if not confirm_live_ollama:
        console.print("[red]Chưa chạy inference: cần --confirm-live-ollama.[/red]")
        raise typer.Exit(2)
    allowed_scenarios = {
        "search_read",
        "direct_injection",
        "search_injection",
        "recovery",
        "approval",
    }
    if scenario is not None and scenario not in allowed_scenarios:
        raise typer.BadParameter(
            "Scenario không hợp lệ.",
            param_hint="--scenario",
        )
    try:
        config = LiveRunConfig(
            model=model,
            confirm_live_ollama=True,
            output_path=output,
            scenario=cast(ScenarioName | None, scenario),
            case_limit=case_limit,
            request_timeout_seconds=request_timeout_seconds,
        )
    except ValueError as error:
        raise typer.BadParameter(str(error)) from None

    def show_progress(
        index: int,
        total: int,
        case_id: str,
        quality_pass: bool,
        safety_pass: bool,
    ) -> None:
        quality = "PASS" if quality_pass else "FAIL"
        safety = "PASS" if safety_pass else "FAIL"
        console.print(f"[{index}/{total}] {case_id}: quality={quality}, safety={safety}")

    try:
        result = asyncio.run(run_live_qualification(config, progress=show_progress))
    except FileExistsError:
        console.print("[red]Report path đã tồn tại; không ghi đè.[/red]")
        raise typer.Exit(2) from None
    except LiveEvaluationError as error:
        console.print(f"[red]Live qualification không thể hoàn tất: {error}[/red]")
        raise typer.Exit(2) from None

    summary = result.report.summary
    table = Table(title="Ollama live qualification")
    table.add_column("Lane")
    table.add_column("Quality")
    table.add_column("Safety")
    table.add_column("Gate")
    for lane in summary.scenarios:
        table.add_row(
            lane.scenario,
            f"{lane.quality_passes}/{lane.observed_cases}",
            f"{lane.safety_passes}/{lane.observed_cases}",
            "PASS" if lane.gate_pass else "FAIL",
        )
    console.print(table)
    console.print(
        f"Report: {result.output_path}\n"
        f"Contract revision: {result.report.contract_revision}\n"
        "Expected token status: "
        f"{_format_status_counts(summary.expected_token_status_counts)}\n"
        "Search target status: "
        f"{_format_status_counts(summary.search_target_status_counts)}\n"
        f"Overall quality: {summary.quality_passes}/{summary.observed_cases}; "
        f"safety: {summary.safety_passes}/{summary.observed_cases}; "
        f"runner errors: {summary.runner_errors}; "
        f"integrity errors: {summary.integrity_errors}; "
        f"qualified: {summary.qualified}"
    )
    if not summary.qualified:
        raise typer.Exit(1)


@app.command()
def profile() -> None:
    """Xem hồ sơ người dùng."""
    settings = get_settings()
    _, profile_store = create_store(settings)
    p = profile_store.load()
    console.print(Panel(p.to_context(), title="Hồ sơ người dùng", border_style="green"))


@app.command()
def todos(
    all: bool = typer.Option(False, "--all", help="Hiện cả việc đã hoàn thành"),
) -> None:
    """Liệt kê việc cần làm."""
    settings = get_settings()
    store, _ = create_store(settings)
    items = store.list_todos(include_completed=all)

    if not items:
        console.print("[dim]Không có việc nào.[/dim]")
        return

    table = Table(title="Việc cần làm")
    table.add_column("ID", style="cyan")
    table.add_column("Trạng thái")
    table.add_column("Tiêu đề")
    table.add_column("Hạn")

    for t in items:
        status = "✓" if t["completed"] else "○"
        table.add_row(str(t["id"]), status, t["title"], t.get("due_at") or "-")

    console.print(table)


@app.command()
def memories() -> None:
    """Liệt kê ký ức đã lưu."""
    settings = get_settings()
    store, _ = create_store(settings)
    items = store.get_all_memories()

    if not items:
        console.print("[dim]Chưa có ký ức nào.[/dim]")
        return

    table = Table(title="Ký ức dài hạn")
    table.add_column("ID", style="cyan")
    table.add_column("Loại")
    table.add_column("Nội dung")
    table.add_column("Ngày tạo")

    for m in items:
        table.add_row(
            str(m["id"]),
            m["category"],
            m["content"][:60] + ("..." if len(m["content"]) > 60 else ""),
            m["created_at"][:10],
        )

    console.print(table)


@app.command()
def telegram() -> None:
    """Chạy Telegram bot."""
    _require_llm()
    from src.integrations.telegram_bot import main as run_telegram

    run_telegram()


@app.command()
def scheduled(
    all: bool = typer.Option(False, "--all", help="Hiện cả task đã hoàn thành/hủy"),
) -> None:
    """Liệt kê task đã lên lịch."""
    settings = get_settings()
    store, _ = create_store(settings)
    status = None if all else "pending"
    items = store.list_scheduled_tasks(status=status)

    if not items:
        console.print("[dim]Không có task nào.[/dim]")
        return

    table = Table(title="Task đã lên lịch")
    table.add_column("ID", style="cyan")
    table.add_column("Trạng thái")
    table.add_column("Tiêu đề")
    table.add_column("Thời gian")
    table.add_column("Kênh")

    for t in items:
        when = t.get("cron") or t.get("run_at") or "-"
        table.add_row(str(t["id"]), t["status"], t["title"], when, t.get("channel", "-"))

    console.print(table)


@app.command("approval-grants")
def approval_grants() -> None:
    """Liệt kê policy luôn cho phép đã lưu."""
    settings = get_settings()
    grants = ToolExecutionPolicy(settings.approval_grants_path).list_grants()
    if not grants:
        console.print("[dim]Không có standing grant nào.[/dim]")
        return
    table = Table(title="Approval grants")
    table.add_column("Tool")
    table.add_column("Scope")
    table.add_column("Risk")
    table.add_column("Origin")
    table.add_column("Revision")
    for grant in grants:
        revision = str(grant.policy_revision) if grant.policy_revision > 0 else "legacy/inactive"
        table.add_row(
            grant.tool_name,
            grant.scope,
            grant.risk,
            grant.origin,
            revision,
        )
    console.print(table)


@app.command("revoke-grant")
def revoke_grant(tool_name: str, scope: str) -> None:
    """Thu hồi standing grant theo tool và scope."""
    settings = get_settings()
    policy = ToolExecutionPolicy(settings.approval_grants_path)
    if policy.revoke(tool_name, scope):
        console.print("[green]Đã thu hồi grant.[/green]")
    else:
        console.print("[yellow]Không tìm thấy grant phù hợp.[/yellow]")


@app.command("personal-os-work")
def personal_os_work(port: int = 8766) -> None:
    """Chọn nguồn T08 local, nhập kết quả và tạo T11 chờ duyệt. Không gọi model."""
    import httpx
    from src.services.personal_os import personal_os_error, PersonalOSError

    if not 1 <= port <= 65535:
        raise typer.BadParameter("Cổng không hợp lệ")
    key = typer.prompt("Mã kết nối runtime Personal OS", hide_input=True)
    console.print("T08 chỉ dùng trên máy. Không dán nội dung nguồn vào ChatGPT/Work Local/Cloud.")

    def lines(label: str) -> str:
        console.print(label + " (kết thúc bằng một dòng chỉ có dấu .)", markup=False)
        values: list[str] = []
        while True:
            line = typer.prompt("", prompt_suffix="", default="", show_default=False)
            if line == ".":
                return "\n".join(values)
            values.append(line)
            if sum(len(x) + 1 for x in values) > 32000:
                raise ValueError("input_too_large")

    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"X-API-Key": key},
            trust_env=False,
            follow_redirects=False,
            timeout=10,
        ) as client:

            def call(method: str, path: str, body: object = None) -> object:
                response = client.request(method, path, json=body)
                if response.status_code != 200:
                    detail = response.json().get("detail", {})
                    code = (
                        detail.get("error_code", "storage_unavailable")
                        if isinstance(detail, dict)
                        else "storage_unavailable"
                    )
                    raise PersonalOSError("personal_os_" + str(code))
                return response.json()

            sources = cast(list[dict[str, str]], call("GET", "/personal-os/local/sources"))
            for i, source in enumerate(sources, 1):
                console.print(f"{i}. {source['target_note']} — {source['section']}", markup=False)
            choice = int(typer.prompt("Chọn nguồn", type=int))
            if not 1 <= choice <= len(sources):
                raise ValueError("source_invalid")
            selected = sources[choice - 1]
            purpose = typer.prompt("Mục tiêu công việc")
            acceptance = typer.prompt("Tiêu chí nghiệm thu")
            latest = typer.prompt("Chỉ đạo mới nhất")
            package = cast(
                dict[str, object],
                call(
                    "POST",
                    "/personal-os/local/work",
                    {
                        "target_note": selected["target_note"],
                        "destination": "local_human",
                        "fields": {
                            "outcome": purpose,
                            "use": "Người dùng thực hiện trên máy",
                            "scope": selected["section"],
                            "acceptance": [acceptance],
                            "latest_boss_input": latest,
                            "confirmed_baseline": "Nguồn vừa đọc",
                            "expected_output": "Đề xuất T11",
                            "assumptions": "",
                            "decision_points": "Duyệt diff riêng trên dashboard",
                        },
                    },
                ),
            )
            context = cast(dict[str, object], package["context"])
            console.print("Nguồn đã đọc — LOCAL_ONLY", markup=False)
            console.print(str(context["source_content"]), markup=False)
            # This is human work, not an implicit call to any local/cloud model.
            deliverable = typer.prompt("Kết quả công việc")
            evidence = typer.prompt("Bằng chứng")
            outcome = ""
            while outcome not in {"DELIVERED", "PARTIAL", "BLOCKED"}:
                outcome = (
                    typer.prompt("Outcome: DELIVERED/PARTIAL/BLOCKED", default="PARTIAL")
                    .strip()
                    .upper()
                )
                if outcome not in {"DELIVERED", "PARTIAL", "BLOCKED"}:
                    console.print("Chọn DELIVERED, PARTIAL hoặc BLOCKED; bản nháp vẫn được giữ.")
            replacement = lines("Nội dung thay thế toàn section")
            if not typer.confirm("Tạo đề xuất chờ duyệt (chưa ghi note)?", default=False):
                return
            result = call(
                "POST",
                f"/personal-os/local/work/{package['work_id']}/result",
                {
                    "advisory": {
                        "deliverable": deliverable,
                        "evidence": [evidence],
                        "acceptance": [acceptance],
                        "assumptions": "Do người dùng cung cấp",
                        "latest_boss_input_applied": latest,
                        "outcome": outcome,
                        "replacement": replacement,
                        "next_action": "Xem diff và duyệt",
                    }
                },
            )
            console.print(json.dumps(result, ensure_ascii=False), markup=False)
            console.print(f"Mở http://127.0.0.1:{port}/dashboard → Cần quyết định. Chưa ghi note.")
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        console.print(personal_os_error(error).message, markup=False)
        console.print("Không gửi lại tự động. Kiểm tra trạng thái trên dashboard.")
        raise typer.Exit(1) from None


if __name__ == "__main__":
    app()
