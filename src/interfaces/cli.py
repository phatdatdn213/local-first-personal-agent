"""CLI interface."""

from __future__ import annotations

import asyncio

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from src.config.settings import get_settings, require_loopback_host
from src.core.approval import ToolExecutionPolicy
from src.core.bootstrap import bootstrap
from src.core.diagnostics import CheckStatus, check_local_ollama, inspect_configuration
from src.core.types import SessionMode
from src.tools.registry import create_default_registry, create_services, create_store

app = typer.Typer(name="tro-li", help="Trợ lý cá nhân AI Agent")
console = Console()


async def _resolve_pending_approvals(agent: object, response: str) -> str:
    """Resolve structured approvals locally; never infer consent through the LLM."""
    from src.core.agent import Agent

    assert isinstance(agent, Agent)
    while agent.pending_approvals:
        console.print("\n[bold yellow]Cần phê duyệt:[/bold yellow]")
        console.print(Markdown(response))
        action = agent.pending_approvals[0]
        prompt = "[bold]Chọn [y] approve once"
        if action["allow_always"]:
            prompt += (
                f", [a] always allow {action['persistent_scope']} (rev {action['policy_revision']})"
            )
        prompt += ", [n] reject:[/bold] "
        choice = console.input(prompt).strip().lower()
        if choice == "y":
            response = await agent.approve(action["id"])
        elif choice == "a" and action["allow_always"]:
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


if __name__ == "__main__":
    app()
