"""Bootstrap boundaries for scheduled agent tasks."""

from types import SimpleNamespace

import pytest

from src.config.settings import Settings
from src.core.bootstrap import _run_scheduled_agent, bootstrap
from src.core.types import DataClassification, SessionMode


class ScheduledSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, SessionMode]] = []
        self.closed = False

    async def run_result(
        self,
        prompt: str,
        origin: str,
        *,
        session_mode: SessionMode,
    ) -> SimpleNamespace:
        self.calls.append((prompt, origin, session_mode))
        return SimpleNamespace(
            response="public result",
            effective_classification=DataClassification.PUBLIC,
            pending_approvals=(),
        )

    async def close(self) -> None:
        self.closed = True


class RootAgent:
    def __init__(self, session: ScheduledSession) -> None:
        self.session = session
        self.session_refs: list[str] = []

    def fork_session(self, session_ref: str) -> ScheduledSession:
        self.session_refs.append(session_ref)
        return self.session


@pytest.mark.asyncio
async def test_scheduled_agent_uses_fresh_public_session_and_closes_it() -> None:
    session = ScheduledSession()
    root = RootAgent(session)

    result = await _run_scheduled_agent(  # type: ignore[arg-type]
        root,
        {"id": 42, "prompt": "public task"},
    )

    assert result == "public result"
    assert root.session_refs == ["scheduler:42"]
    assert session.calls == [
        ("public task", "background", SessionMode.PUBLIC_RESEARCH),
    ]
    assert session.closed is True


@pytest.mark.asyncio
async def test_scheduled_agent_closes_session_after_failure() -> None:
    class FailingSession(ScheduledSession):
        async def run_result(
            self,
            prompt: str,
            origin: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            raise RuntimeError("test failure")

    session = FailingSession()
    root = RootAgent(session)

    with pytest.raises(RuntimeError, match="test failure"):
        await _run_scheduled_agent(  # type: ignore[arg-type]
            root,
            {"id": 7, "prompt": "public task"},
        )

    assert session.closed is True


@pytest.mark.asyncio
async def test_scheduled_agent_fails_closed_before_notifier_for_local_output() -> None:
    class LocalOutputSession(ScheduledSession):
        async def run_result(
            self,
            prompt: str,
            origin: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                response="must not leave machine",
                effective_classification=DataClassification.LOCAL_ONLY,
                pending_approvals=(),
            )

    session = LocalOutputSession()
    root = RootAgent(session)

    with pytest.raises(RuntimeError, match="không đủ điều kiện"):
        await _run_scheduled_agent(  # type: ignore[arg-type]
            root,
            {"id": 9, "prompt": "public task"},
        )

    assert session.closed is True


@pytest.mark.asyncio
async def test_scheduled_agent_fails_closed_with_pending_action() -> None:
    class PendingSession(ScheduledSession):
        async def run_result(
            self,
            prompt: str,
            origin: str,
            *,
            session_mode: SessionMode,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                response="approval required",
                effective_classification=DataClassification.PUBLIC,
                pending_approvals=({"id": "pending"},),
            )

    session = PendingSession()
    root = RootAgent(session)

    with pytest.raises(RuntimeError, match="không đủ điều kiện"):
        await _run_scheduled_agent(  # type: ignore[arg-type]
            root,
            {"id": 10, "prompt": "public task"},
        )

    assert session.closed is True


@pytest.mark.asyncio
async def test_scheduled_agent_rejects_non_text_prompt_before_fork() -> None:
    session = ScheduledSession()
    root = RootAgent(session)

    with pytest.raises(ValueError, match="prompt không hợp lệ"):
        await _run_scheduled_agent(  # type: ignore[arg-type]
            root,
            {"id": 1, "prompt": {"not": "text"}},
        )

    assert root.session_refs == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scheduler_enabled", "expected_names"),
    [
        (
            False,
            {
                "list_scheduled_tasks",
                "cancel_scheduled_task",
                "delete_scheduled_task",
            },
        ),
        (
            True,
            {
                "schedule_task",
                "list_scheduled_tasks",
                "cancel_scheduled_task",
                "delete_scheduled_task",
            },
        ),
    ],
)
async def test_bootstrap_keeps_scheduler_cleanup_available_when_execution_is_disabled(
    tmp_path,
    scheduler_enabled: bool,
    expected_names: set[str],
) -> None:
    data_dir = tmp_path / "data"
    settings = Settings(
        _env_file=None,
        data_dir=data_dir,
        notes_dir=data_dir / "notes",
        approval_grants_path=data_dir / "approval_grants.json",
        scheduler_receipts_path=data_dir / "scheduler_receipts.json",
        mcp_config_path=tmp_path / "missing-mcp-config.json",
        rules_dir=tmp_path / "rules",
        skills_dir=tmp_path / "skills",
        read_file_roots=str(tmp_path),
        scheduler_enabled=scheduler_enabled,
        scheduler_restore_pending=False,
    )

    agent, scheduler = await bootstrap(settings)
    try:
        names = {tool.name for tool in agent.tools_registry.list_tools()}
        scheduler_names = {
            "schedule_task",
            "list_scheduled_tasks",
            "cancel_scheduled_task",
            "delete_scheduled_task",
        }
        assert names & scheduler_names == expected_names
    finally:
        await scheduler.stop()
        await agent.close()
