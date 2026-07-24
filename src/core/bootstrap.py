"""Bootstrap agent + scheduler."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.core.agent import Agent, create_agent
from src.integrations.notifier import default_notifier
from src.services.scheduler import SchedulerService
from src.tools.builtin.schedule_tools import (
    CancelScheduledTaskTool,
    ListScheduledTasksTool,
    ScheduleTaskTool,
)
from src.tools.registry import create_store


async def bootstrap(settings: Settings | None = None) -> tuple[Agent, SchedulerService]:
    settings = settings or Settings()
    store, _ = create_store(settings)
    agent = await create_agent(settings)

    scheduler = SchedulerService(store, settings)

    async def task_handler(task: dict[str, Any]) -> str:
        prompt = task.get("prompt")
        if not isinstance(prompt, str):
            raise ValueError("Scheduled task prompt không hợp lệ")
        if task.get("channel") == "agent":
            return await agent.run(prompt, origin="background")
        return prompt

    scheduler.set_handler(task_handler)
    scheduler.set_notifier(lambda title, msg: default_notifier(settings, title, msg))
    agent.tools_registry.register(ScheduleTaskTool(scheduler))
    agent.tools_registry.register(ListScheduledTasksTool(scheduler))
    agent.tools_registry.register(CancelScheduledTaskTool(scheduler))

    if settings.scheduler_enabled:
        await scheduler.start()

    return agent, scheduler
