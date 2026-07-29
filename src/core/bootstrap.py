"""Bootstrap agent + scheduler."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.core.agent import Agent, create_agent
from src.core.types import DataClassification, SessionMode
from src.delegation import AgentConnectorRegistry
from src.integrations.notifier import default_notifier
from src.services.scheduler import SchedulerService
from src.tools.builtin.schedule_tools import (
    CancelScheduledTaskTool,
    DeleteScheduledTaskTool,
    ListScheduledTasksTool,
    ScheduleTaskTool,
)
from src.tools.registry import create_store


async def _run_scheduled_agent(root_agent: Agent, task: dict[str, Any]) -> str:
    """Run one approved public task without sharing conversation or local context."""

    prompt = task.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("Scheduled task prompt không hợp lệ")
    task_id = task.get("id")
    session = root_agent.fork_session(
        f"scheduler:{task_id}" if isinstance(task_id, int) else "scheduler"
    )
    try:
        result = await session.run_result(
            prompt,
            origin="background",
            session_mode=SessionMode.PUBLIC_RESEARCH,
        )
        if result.effective_classification != DataClassification.PUBLIC or result.pending_approvals:
            raise RuntimeError("Scheduled agent tạo output không đủ điều kiện gửi ra ngoài.")
        return result.response
    finally:
        await session.close()


async def bootstrap(
    settings: Settings | None = None,
    *,
    connector_registry: AgentConnectorRegistry | None = None,
) -> tuple[Agent, SchedulerService]:
    settings = settings or Settings()
    store, _ = create_store(settings)
    if connector_registry is None:
        agent = await create_agent(settings)
    else:
        agent = await create_agent(
            settings,
            connector_registry=connector_registry,
        )

    scheduler = SchedulerService(store, settings)

    async def task_handler(task: dict[str, Any]) -> str:
        if task.get("channel") == "agent":
            return await _run_scheduled_agent(agent, task)
        prompt = task.get("prompt")
        if not isinstance(prompt, str):
            raise ValueError("Scheduled task prompt không hợp lệ")
        return prompt

    scheduler.set_handler(task_handler)
    scheduler.set_notifier(lambda title, msg: default_notifier(settings, title, msg))

    # Read/cancel/history cleanup remain available while execution is disabled,
    # so an operator can safely inspect and retire persisted tasks.
    agent.tools_registry.register(ListScheduledTasksTool(scheduler))
    agent.tools_registry.register(CancelScheduledTaskTool(scheduler))
    agent.tools_registry.register(DeleteScheduledTaskTool(scheduler))

    if settings.scheduler_enabled:
        agent.tools_registry.register(ScheduleTaskTool(scheduler))
        await scheduler.start()

    return agent, scheduler
