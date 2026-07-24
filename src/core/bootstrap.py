"""Bootstrap agent + scheduler."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.core.agent import Agent, create_agent
from src.core.types import DataClassification, SessionMode
from src.integrations.notifier import default_notifier
from src.services.scheduler import SchedulerService
from src.tools.builtin.schedule_tools import (
    CancelScheduledTaskTool,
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


async def bootstrap(settings: Settings | None = None) -> tuple[Agent, SchedulerService]:
    settings = settings or Settings()
    store, _ = create_store(settings)
    agent = await create_agent(settings)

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
    agent.tools_registry.register(ScheduleTaskTool(scheduler))
    agent.tools_registry.register(ListScheduledTasksTool(scheduler))
    agent.tools_registry.register(CancelScheduledTaskTool(scheduler))

    if settings.scheduler_enabled:
        await scheduler.start()

    return agent, scheduler
