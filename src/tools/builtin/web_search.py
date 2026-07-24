"""Web search tool — DuckDuckGo."""

import asyncio
from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool


class WebSearchTool(Tool):
    name = "web_search"
    description = (
        "Tìm kiếm thông tin trên web. Dùng khi cần tin tức, giá cả, thời tiết, "
        "hoặc thông tin cập nhật mà bạn không biết chắc."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Từ khóa tìm kiếm"},
            "max_results": {
                "type": "integer",
                "description": "Số kết quả tối đa",
                "default": 5,
                "minimum": 1,
                "maximum": 20,
            },
        },
        "required": ["query"],
    }
    risk_level = RiskLevel.EXTERNAL
    output_classification = DataClassification.PUBLIC
    external_data_transfer = True

    def __init__(self, default_max_results: int = 5) -> None:
        self._default_max = default_max_results

    async def execute(self, **kwargs: Any) -> ToolResult:
        query = kwargs.get("query", "").strip()
        if not query:
            return ToolResult(success=False, output="", error="Query không được trống")
        try:
            requested_max = int(kwargs.get("max_results", self._default_max))
        except (TypeError, ValueError):
            return ToolResult(success=False, output="", error="max_results không hợp lệ")
        if requested_max < 1:
            return ToolResult(success=False, output="", error="max_results không hợp lệ")
        max_results = min(requested_max, self._default_max)

        try:
            from duckduckgo_search import DDGS

            def search() -> list[str]:
                results: list[str] = []
                with DDGS(timeout=10) as ddgs:
                    for item in ddgs.text(query, max_results=max_results):
                        results.append(
                            f"- {item.get('title', '')}\n"
                            f"  {item.get('href', '')}\n"
                            f"  {item.get('body', '')}"
                        )
                return results

            results = await asyncio.to_thread(search)

            if not results:
                return ToolResult(success=True, output="Không tìm thấy kết quả.")
            return ToolResult(success=True, output="\n\n".join(results))
        except Exception:
            return ToolResult(success=False, output="", error="Web search thất bại.")
