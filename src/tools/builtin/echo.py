"""Echo tool — trả lại input."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool


class EchoTool(Tool):
    name = "echo"
    description = "Trả lại nội dung text được truyền vào. Dùng để kiểm tra hoặc lặp lại thông tin."
    parameters = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Nội dung cần echo"},
        },
        "required": ["text"],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.PUBLIC

    async def execute(self, **kwargs: Any) -> ToolResult:
        text = kwargs.get("text", "")
        return ToolResult(success=True, output=text)
