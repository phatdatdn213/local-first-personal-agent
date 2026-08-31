"""Synthetic-only app factory used by the Phase 6 browser qualification."""

from __future__ import annotations

from typing import Any

from src.config.settings import Settings
from src.interfaces.api import create_app


def _learning_plan() -> dict[str, Any]:
    return {
        "schema_version": "learning_plan_result.v1",
        "title": "Lộ trình Python synthetic",
        "goal": "Hoàn thành một chương trình local nhỏ",
        "assumptions": ["Dữ liệu qualification hoàn toàn synthetic"],
        "pace": {"weeks": 2, "sessions_per_week": 2, "minutes_per_session": 30},
        "stages": [
            {
                "stage_id": "p1",
                "title": "Nền tảng",
                "objective": "Hiểu cấu trúc chương trình",
                "estimated_sessions": 2,
                "activities": [
                    "Đọc cú pháp cơ bản",
                    "Viết chương trình hello local",
                ],
                "deliverable": "Một script synthetic",
                "completion_criteria": ["Script chạy với input synthetic"],
            },
            {
                "stage_id": "p2",
                "title": "Thực hành",
                "objective": "Tách logic thành hàm nhỏ",
                "estimated_sessions": 2,
                "activities": ["Refactor script thành hai hàm"],
                "deliverable": "Một module synthetic",
                "completion_criteria": ["Các hàm có trách nhiệm rõ ràng"],
            },
        ],
        "first_session": {
            "objective": "Viết chương trình đầu tiên",
            "steps": ["Tạo input synthetic", "Chạy local"],
            "deliverable": "Một output synthetic",
        },
        "review_questions": ["Có thể giải thích từng hàm không?"],
        "research_questions": [],
        "safety_notes": ["Không dùng dữ liệu người dùng thật"],
    }


class SyntheticMentorBridge:
    def __init__(self) -> None:
        self.execution = {
            "execution_id": "a" * 32,
            "execution_mode": "api",
            "execution_channel": "local",
            "state": "completed",
            "workflow": "learning_plan",
            "requested_action": "draft",
            "step_id": "s1",
            "completed_steps": 1,
            "total_steps": 1,
            "prompt": None,
            "result": _learning_plan(),
            "failure_reason": None,
        }

    async def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "manual_available": True,
            "local_available": True,
            "local_workflows": ["email_draft", "language_practice", "learning_plan"],
            "api_available": False,
            "message": "Synthetic local qualification fixture sẵn sàng.",
        }

    async def start(self, **values: Any) -> dict[str, Any]:
        raise RuntimeError("manual path is outside this visual fixture")

    async def execute_local(self, **values: Any) -> dict[str, Any]:
        if values.get("workflow") != "learning_plan":
            raise RuntimeError("only learning_plan is available")
        return dict(self.execution)

    async def get_execution(self, execution_id: str) -> dict[str, Any]:
        if execution_id != self.execution["execution_id"]:
            raise RuntimeError("execution not found")
        return dict(self.execution)

    async def list_executions(self, **values: Any) -> dict[str, Any]:
        return {
            "schema_version": "specialist_lifecycle_page.v1",
            "items": [],
            "state_filter": values.get("state"),
            "limit": values["limit"],
            "offset": values["offset"],
            "next_offset": None,
        }

    async def get_execution_review(self, execution_id: str) -> dict[str, Any]:
        raise RuntimeError("review detail is unavailable in this fixture")

    async def import_manual_result(
        self,
        execution_id: str,
        result_json: str,
    ) -> dict[str, Any]:
        raise RuntimeError("manual import is outside this visual fixture")

    async def close(self) -> None:
        pass


def create_visual_app():
    settings = Settings(_env_file=None)
    return create_app(
        settings,
        orchestrator_cloud_bridge=SyntheticMentorBridge(),
    )
