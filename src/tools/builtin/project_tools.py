"""Code-owned Project mutation tools used behind the approval boundary."""

from __future__ import annotations

from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, SessionMode, ToolResult
from src.services.projects import MilestoneStatus, ProjectService, ProjectStatus
from src.tools.base import Tool


class _ProjectWriteTool(Tool):
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY
    allowed_session_modes = frozenset({SessionMode.LOCAL_ASSISTANT})
    routing_fallback_enabled = False
    explicit_routing_only = True

    def __init__(self, service: ProjectService) -> None:
        self._service = service


class CreateProjectTool(_ProjectWriteTool):
    name = "create_project"
    description = "Tạo một Project local sau khi người dùng phê duyệt exact preview."
    parameters = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "minLength": 1, "maxLength": 180},
            "goal": {"type": "string", "minLength": 1, "maxLength": 1200},
            "description": {"type": "string", "maxLength": 4000},
            "due_at": {"type": "string", "maxLength": 64},
            "data_class": {
                "type": "string",
                "enum": ["company", "personal", "public", "local_only"],
            },
        },
        "required": ["title", "goal", "description", "data_class"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "project:create"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            project_id = self._service.create(**kwargs)
        except (ValueError, RuntimeError):
            return ToolResult(False, "", "Không thể tạo Project từ dữ liệu đã phê duyệt.")
        return ToolResult(True, f"Đã tạo Project #{project_id}.")


class UpdateProjectTool(_ProjectWriteTool):
    name = "update_project"
    description = "Cập nhật nội dung Project local sau khi người dùng phê duyệt."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "title": {"type": "string", "minLength": 1, "maxLength": 180},
            "goal": {"type": "string", "minLength": 1, "maxLength": 1200},
            "description": {"type": "string", "maxLength": 4000},
            "due_at": {"type": "string", "maxLength": 64},
        },
        "required": ["project_id", "title", "goal", "description"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"project:{arguments.get('project_id')}:update"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            changed = self._service.update(**kwargs)
        except (ValueError, RuntimeError):
            changed = False
        if not changed:
            return ToolResult(False, "", "Project không còn đủ điều kiện để cập nhật.")
        return ToolResult(True, f"Đã cập nhật Project #{kwargs['project_id']}.")


class ChangeProjectStatusTool(_ProjectWriteTool):
    name = "change_project_status"
    description = "Chuyển trạng thái Project theo lifecycle hợp lệ sau phê duyệt."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "target_status": {
                "type": "string",
                "enum": ["active", "paused", "completed", "archived"],
            },
        },
        "required": ["project_id", "target_status"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"project:{arguments.get('project_id')}:status:{arguments.get('target_status')}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        project_id = kwargs.get("project_id")
        try:
            changed = self._service.change_status(
                project_id,
                ProjectStatus(kwargs.get("target_status")),
            )
        except (ValueError, RuntimeError):
            changed = False
        if not changed:
            return ToolResult(False, "", "Project không còn ở trạng thái cho phép chuyển đổi.")
        return ToolResult(True, f"Đã đổi trạng thái Project #{project_id}.")


class ChangeProjectDataClassTool(_ProjectWriteTool):
    name = "change_project_data_class"
    description = "Đổi phân loại canonical của Project sau exact approval."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "data_class": {
                "type": "string",
                "enum": ["company", "personal", "public", "local_only"],
            },
        },
        "required": ["project_id", "data_class"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"project:{arguments.get('project_id')}:data-class:{arguments.get('data_class')}"

    async def execute(self, **kwargs: Any) -> ToolResult:
        project_id = kwargs.get("project_id")
        try:
            changed = self._service.change_data_class(project_id, kwargs.get("data_class"))
        except (ValueError, RuntimeError):
            changed = False
        if not changed:
            return ToolResult(False, "", "Không thể đổi phân loại Project.")
        return ToolResult(True, f"Đã đổi phân loại Project #{project_id}.")


class CreateProjectMilestoneTool(_ProjectWriteTool):
    name = "create_project_milestone"
    description = "Thêm milestone local vào Project sau phê duyệt."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "title": {"type": "string", "minLength": 1, "maxLength": 180},
            "sequence": {"type": "integer", "minimum": 1, "maximum": 10000},
            "due_at": {"type": "string", "maxLength": 64},
        },
        "required": ["project_id", "title", "sequence"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"project:{arguments.get('project_id')}:milestone:create"

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            milestone_id = self._service.create_milestone(**kwargs)
        except (ValueError, RuntimeError):
            milestone_id = None
        if milestone_id is None:
            return ToolResult(False, "", "Không thể thêm milestone vào Project.")
        return ToolResult(True, f"Đã tạo milestone #{milestone_id}.")


class ChangeProjectMilestoneStatusTool(_ProjectWriteTool):
    name = "change_project_milestone_status"
    description = "Đổi trạng thái milestone local sau phê duyệt."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "milestone_id": {"type": "integer", "minimum": 1},
            "target_status": {"type": "string", "enum": ["pending", "completed"]},
        },
        "required": ["project_id", "milestone_id", "target_status"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return (
            f"project:{arguments.get('project_id')}:milestone:"
            f"{arguments.get('milestone_id')}:status:{arguments.get('target_status')}"
        )

    async def execute(self, **kwargs: Any) -> ToolResult:
        project_id = kwargs.get("project_id")
        milestone_id = kwargs.get("milestone_id")
        try:
            changed = self._service.change_milestone_status(
                project_id,
                milestone_id,
                MilestoneStatus(kwargs.get("target_status")),
            )
        except (ValueError, RuntimeError):
            changed = False
        if not changed:
            return ToolResult(False, "", "Milestone không còn đủ điều kiện để đổi trạng thái.")
        return ToolResult(True, f"Đã đổi trạng thái milestone #{milestone_id}.")


class LinkTodoToProjectTool(_ProjectWriteTool):
    name = "link_todo_to_project"
    description = "Liên kết Todo hiện có với Project hoặc milestone sau phê duyệt."
    parameters = {
        "type": "object",
        "properties": {
            "project_id": {"type": "integer", "minimum": 1},
            "todo_id": {"type": "integer", "minimum": 1},
            "milestone_id": {"type": "integer", "minimum": 1},
        },
        "required": ["project_id", "todo_id"],
        "additionalProperties": False,
    }

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return f"project:{arguments.get('project_id')}:todo:{arguments.get('todo_id')}:link"

    async def execute(self, **kwargs: Any) -> ToolResult:
        project_id = kwargs.get("project_id")
        todo_id = kwargs.get("todo_id")
        try:
            changed = self._service.link_todo(project_id, todo_id, kwargs.get("milestone_id"))
        except (ValueError, RuntimeError):
            changed = False
        if not changed:
            return ToolResult(False, "", "Không thể liên kết Todo với Project đã chọn.")
        return ToolResult(True, f"Đã liên kết Todo #{todo_id} với Project #{project_id}.")


PROJECT_ACTION_TOOL_NAMES = frozenset(
    {
        CreateProjectTool.name,
        UpdateProjectTool.name,
        ChangeProjectStatusTool.name,
        ChangeProjectDataClassTool.name,
        CreateProjectMilestoneTool.name,
        ChangeProjectMilestoneStatusTool.name,
        LinkTodoToProjectTool.name,
    }
)


__all__ = [
    "PROJECT_ACTION_TOOL_NAMES",
    "ChangeProjectMilestoneStatusTool",
    "ChangeProjectStatusTool",
    "ChangeProjectDataClassTool",
    "CreateProjectMilestoneTool",
    "CreateProjectTool",
    "LinkTodoToProjectTool",
    "UpdateProjectTool",
]
