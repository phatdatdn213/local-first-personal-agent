"""Profile tool — cập nhật thông tin người dùng."""

from typing import Any

from src.core.approval import RiskLevel
from src.core.types import DataClassification
from src.core.types import ToolResult
from src.memory.profile import ProfileStore
from src.tools.base import Tool


class UpdateProfileTool(Tool):
    name = "update_profile"
    description = (
        "Cập nhật thông tin hồ sơ người dùng: tên, timezone, ngôn ngữ, sở thích. "
        "Dùng khi người dùng giới thiệu bản thân hoặc thay đổi preference."
    )
    parameters = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Tên người dùng"},
            "timezone": {"type": "string", "description": "Timezone IANA, ví dụ Asia/Ho_Chi_Minh"},
            "language": {"type": "string", "description": "Mã ngôn ngữ, ví dụ vi, en"},
            "preference_key": {"type": "string", "description": "Key sở thích cần lưu"},
            "preference_value": {"type": "string", "description": "Giá trị sở thích"},
        },
        "required": [],
    }
    risk_level = RiskLevel.LOCAL_WRITE
    output_classification = DataClassification.LOCAL_ONLY

    def __init__(self, profile_store: ProfileStore) -> None:
        self._profile = profile_store

    async def execute(self, **kwargs: Any) -> ToolResult:
        updates: dict[str, Any] = {}
        if kwargs.get("name"):
            updates["name"] = kwargs["name"]
        if kwargs.get("timezone"):
            updates["timezone"] = kwargs["timezone"]
        if kwargs.get("language"):
            updates["language"] = kwargs["language"]
        if kwargs.get("preference_key"):
            updates["preferences"] = {kwargs["preference_key"]: kwargs.get("preference_value", "")}

        if not updates:
            profile = self._profile.load()
            return ToolResult(success=True, output=f"Hồ sơ hiện tại:\n{profile.to_context()}")

        profile = self._profile.update(**updates)
        return ToolResult(success=True, output=f"Đã cập nhật hồ sơ:\n{profile.to_context()}")
