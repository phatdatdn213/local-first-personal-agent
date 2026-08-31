"""Scheduled task tools."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.todo_request import MAX_SQLITE_ROWID
from src.core.types import DataClassification, SessionMode, ToolResult
from src.services.scheduler import SchedulerService
from src.tools.base import Tool


def _valid_task_id(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_SQLITE_ROWID


class ScheduleTaskTool(Tool):
    name = "schedule_task"
    description = (
        "Lên lịch nhắc việc hoặc chạy tác vụ sau. "
        "Dùng run_at (ISO 8601) cho một lần, hoặc daily_at (HH:MM) cho hàng ngày."
    )
    parameters = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Tiêu đề task"},
            "prompt": {"type": "string", "description": "Nội dung nhắc hoặc prompt cho agent"},
            "run_at": {"type": "string", "description": "Thời gian chạy ISO 8601 (một lần)"},
            "daily_at": {"type": "string", "description": "Giờ hàng ngày, ví dụ 09:00"},
            "channel": {
                "type": "string",
                "enum": ["notification", "agent"],
                "description": "notification = gửi nhắc, agent = chạy qua agent",
                "default": "notification",
            },
        },
        "required": ["title", "prompt"],
    }
    risk_level = RiskLevel.EXTERNAL
    # This tool can run only from an explicitly public session because it is
    # external. Its confirmation echoes only the already-public request.
    output_classification = DataClassification.PUBLIC
    external_data_transfer = True

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return str(arguments.get("channel", "notification"))

    def __init__(self, scheduler: SchedulerService) -> None:
        self._scheduler = scheduler

    async def execute(self, **kwargs: Any) -> ToolResult:
        title = kwargs.get("title", "").strip()
        prompt = kwargs.get("prompt", "").strip()
        run_at = kwargs.get("run_at")
        daily_at = kwargs.get("daily_at")
        channel = kwargs.get("channel", "notification")

        if not title or not prompt:
            return ToolResult(success=False, output="", error="Thiếu title hoặc prompt")
        if not run_at and not daily_at:
            return ToolResult(success=False, output="", error="Cần run_at hoặc daily_at")
        if channel not in {"notification", "agent"}:
            return ToolResult(success=False, output="", error="Channel không hợp lệ")
        authorization = current_execution_authorization()
        if (
            authorization is None
            or authorization.risk != RiskLevel.EXTERNAL
            or authorization.origin != "interactive"
            or not authorization.matches(self.name, kwargs)
            or authorization.session_mode != SessionMode.PUBLIC_RESEARCH
            or authorization.context_classification != DataClassification.PUBLIC
        ):
            return ToolResult(
                success=False,
                output="",
                error="Thiếu bằng chứng approval cho scheduler.",
            )

        try:
            task_id = self._scheduler.add_and_schedule(
                title=title,
                prompt=prompt,
                run_at=run_at,
                daily_at=daily_at,
                channel=channel,
                approval_id=authorization.approval_id,
                approval_origin=authorization.origin,
                session_mode=authorization.session_mode,
                data_classification=authorization.context_classification,
            )
        except (TypeError, ValueError):
            return ToolResult(success=False, output="", error="Thời gian lên lịch không hợp lệ.")
        when = f"hàng ngày lúc {daily_at}" if daily_at else f"lúc {run_at}"
        return ToolResult(success=True, output=f"Đã lên lịch #{task_id}: {title} ({when})")


class ListScheduledTasksTool(Tool):
    name = "list_scheduled_tasks"
    description = "Liệt kê các task đã lên lịch."
    parameters = {
        "type": "object",
        "properties": {
            "include_completed": {
                "type": "boolean",
                "description": "Bao gồm task đã hoàn thành",
                "default": False,
            },
        },
        "required": [],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, scheduler: SchedulerService) -> None:
        self._scheduler = scheduler

    async def execute(self, **kwargs: Any) -> ToolResult:
        include_completed = kwargs.get("include_completed", False)
        status = None if include_completed else "pending"
        tasks = self._scheduler.list_tasks(status=status)
        if not tasks:
            return ToolResult(success=True, output="Không có task nào.")

        lines = []
        for t in tasks:
            when = t.get("cron") or t.get("run_at") or "?"
            lines.append(f"- #{t['id']} [{t['status']}] {t['title']} | {when} | {t['channel']}")
        return ToolResult(success=True, output="\n".join(lines))


class CancelScheduledTaskTool(Tool):
    name = "cancel_scheduled_task"
    description = "Hủy một task đã lên lịch."
    parameters = {
        "type": "object",
        "properties": {
            "task_id": {
                "type": "integer",
                "description": "ID task cần hủy",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["task_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, scheduler: SchedulerService) -> None:
        self._scheduler = scheduler

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"scheduled-task:{arguments.get('task_id', 'invalid')}:cancel"

    async def execute(self, **kwargs: Any) -> ToolResult:
        task_id = kwargs.get("task_id")
        if not _valid_task_id(task_id):
            return ToolResult(success=False, output="", error="task_id không hợp lệ")
        assert isinstance(task_id, int)
        ok = self._scheduler.cancel(task_id)
        if not ok:
            return ToolResult(success=False, output="", error=f"Không tìm thấy task #{task_id}")
        return ToolResult(success=True, output=f"Đã hủy task #{task_id}")


class DeleteScheduledTaskTool(Tool):
    name = "delete_scheduled_task"
    description = "Xóa vĩnh viễn lịch sử của đúng một task đã kết thúc."
    parameters = {
        "type": "object",
        "properties": {
            "task_id": {
                "type": "integer",
                "description": "ID task cancelled, completed hoặc failed cần xóa",
                "minimum": 1,
                "maximum": MAX_SQLITE_ROWID,
            },
        },
        "required": ["task_id"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.DESTRUCTIVE
    output_classification = DataClassification.LOCAL_ONLY
    routing_fallback_enabled = False

    def __init__(self, scheduler: SchedulerService) -> None:
        self._scheduler = scheduler

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"scheduled-task:{arguments.get('task_id', 'invalid')}:delete"

    async def execute(self, **kwargs: Any) -> ToolResult:
        task_id = kwargs.get("task_id")
        if not _valid_task_id(task_id):
            return ToolResult(success=False, output="", error="task_id không hợp lệ")
        assert isinstance(task_id, int)
        if not self._scheduler.delete_terminal(task_id):
            return ToolResult(
                success=False,
                output="",
                error=f"Task #{task_id} không tồn tại hoặc chưa kết thúc.",
            )
        return ToolResult(success=True, output=f"Đã xóa lịch sử task #{task_id}.")
