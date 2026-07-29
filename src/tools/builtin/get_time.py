"""Get time tool — lấy thời gian hiện tại."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.core.approval import RiskLevel
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool


class GetTimeTool(Tool):
    name = "get_time"
    description = "Lấy ngày giờ hiện tại. Có thể chỉ định timezone (mặc định Asia/Ho_Chi_Minh)."
    parameters = {
        "type": "object",
        "properties": {
            "timezone": {
                "type": "string",
                "description": "Timezone IANA, ví dụ Asia/Ho_Chi_Minh",
                "default": "Asia/Ho_Chi_Minh",
            },
        },
        "required": [],
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.PUBLIC

    async def execute(self, **kwargs: Any) -> ToolResult:
        tz_name = kwargs.get("timezone", "Asia/Ho_Chi_Minh")
        try:
            now = datetime.now(ZoneInfo(tz_name))
            formatted = now.strftime("%A, %d/%m/%Y %H:%M:%S")
            return ToolResult(success=True, output=f"{formatted} ({tz_name})")
        except Exception:
            return ToolResult(success=False, output="", error="Timezone không hợp lệ.")
