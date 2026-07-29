"""One-way, approval-gated capture of public research into Obsidian."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.execution import current_execution_authorization
from src.core.types import DataClassification, SessionMode, ToolResult
from src.services.obsidian import (
    ObsidianResearchError,
    ObsidianResearchService,
    research_note_schema,
)
from src.tools.base import Tool


class SaveResearchNoteTool(Tool):
    name = "save_research_note"
    description = (
        "Lưu một bản tổng hợp nghiên cứu công khai thành ghi chú Markdown mới "
        "trong vault Obsidian local. Chỉ tạo mới, không đọc hoặc ghi đè vault."
    )
    parameters = research_note_schema()
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.PUBLIC
    external_data_transfer = False
    allowed_session_modes = frozenset({SessionMode.PUBLIC_RESEARCH})
    routing_fallback_enabled = False

    def __init__(self, service: ObsidianResearchService) -> None:
        self._service = service

    def approval_scope(self, arguments: dict[str, Any]) -> str:
        return "obsidian:research:create"

    async def execute(self, **kwargs: Any) -> ToolResult:
        authorization = current_execution_authorization()
        if (
            authorization is None
            or authorization.risk != RiskLevel.LOCAL_WRITE
            or authorization.origin != "interactive"
            or not authorization.matches(self.name, kwargs)
            or authorization.session_mode != SessionMode.PUBLIC_RESEARCH
            or authorization.context_classification != DataClassification.PUBLIC
        ):
            return ToolResult(
                success=False,
                output="",
                error="Thiếu bằng chứng approval cho lưu nghiên cứu.",
                classification=DataClassification.PUBLIC,
            )
        try:
            self._service.save(
                title=kwargs.get("title", ""),
                content=kwargs.get("content", ""),
                sources=kwargs.get("sources"),
                tags=kwargs.get("tags"),
            )
        except ObsidianResearchError:
            return ToolResult(
                success=False,
                output="",
                error="Không thể lưu ghi chú nghiên cứu an toàn.",
                classification=DataClassification.PUBLIC,
            )
        return ToolResult(
            success=True,
            output="Đã lưu ghi chú nghiên cứu vào vault Obsidian local.",
            classification=DataClassification.PUBLIC,
        )
