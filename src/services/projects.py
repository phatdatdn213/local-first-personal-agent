"""Deterministic Projects & Goals lifecycle service."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from enum import Enum
from types import MappingProxyType
from typing import Any

from src.core.context_exchange import ContextDataClass
from src.memory.project_migrations import ProjectSchemaStatus, inspect_project_schema
from src.memory.store import DataStore
from src.services.todos import normalize_todo_timestamp

MAX_PROJECT_TITLE_CHARS = 180
MAX_PROJECT_GOAL_CHARS = 1_200
MAX_PROJECT_DESCRIPTION_CHARS = 4_000
MAX_MILESTONE_TITLE_CHARS = 180
MAX_PROJECTS_PER_PAGE = 50
MAX_PROJECT_OFFSET = 10_000
MAX_PROJECT_DETAIL_ITEMS = 100
DEFAULT_PROJECT_DETAIL_ITEMS = 50


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class MilestoneStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"


PROJECT_STATUS_TRANSITIONS: Mapping[ProjectStatus, frozenset[ProjectStatus]] = MappingProxyType(
    {
        ProjectStatus.ACTIVE: frozenset(
            {ProjectStatus.PAUSED, ProjectStatus.COMPLETED, ProjectStatus.ARCHIVED}
        ),
        ProjectStatus.PAUSED: frozenset(
            {ProjectStatus.ACTIVE, ProjectStatus.COMPLETED, ProjectStatus.ARCHIVED}
        ),
        ProjectStatus.COMPLETED: frozenset({ProjectStatus.ARCHIVED}),
        ProjectStatus.ARCHIVED: frozenset(),
    }
)


def _bounded_text(value: object, *, field: str, limit: int, required: bool) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field}_invalid")
    text = value.strip()
    if required and not text:
        raise ValueError(f"{field}_required")
    if len(text) > limit:
        raise ValueError(f"{field}_too_long")
    if any(unicodedata.category(character) in {"Cc", "Cs"} for character in text):
        raise ValueError(f"{field}_invalid")
    return text


def _positive_id(value: object, *, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field}_invalid")
    return value


class ProjectService:
    """Own validation, legal transitions and code-computed progress."""

    def __init__(self, store: DataStore) -> None:
        self._store = store

    def schema_status(self) -> ProjectSchemaStatus:
        return inspect_project_schema(self._store.db_path)

    @staticmethod
    def normalize_project_values(
        *,
        title: object,
        goal: object,
        description: object = "",
        due_at: object = None,
    ) -> dict[str, Any]:
        return {
            "title": _bounded_text(
                title,
                field="project_title",
                limit=MAX_PROJECT_TITLE_CHARS,
                required=True,
            ),
            "goal": _bounded_text(
                goal,
                field="project_goal",
                limit=MAX_PROJECT_GOAL_CHARS,
                required=True,
            ),
            "description": _bounded_text(
                description,
                field="project_description",
                limit=MAX_PROJECT_DESCRIPTION_CHARS,
                required=False,
            ),
            "due_at": normalize_todo_timestamp(due_at, field_name="project_due_at"),
        }

    @staticmethod
    def normalize_milestone_values(
        *,
        title: object,
        sequence: object,
        due_at: object = None,
    ) -> dict[str, Any]:
        if type(sequence) is not int or not 1 <= sequence <= 10_000:
            raise ValueError("milestone_sequence_invalid")
        return {
            "title": _bounded_text(
                title,
                field="milestone_title",
                limit=MAX_MILESTONE_TITLE_CHARS,
                required=True,
            ),
            "sequence": sequence,
            "due_at": normalize_todo_timestamp(due_at, field_name="milestone_due_at"),
        }

    @staticmethod
    def _with_progress(value: dict[str, Any]) -> dict[str, Any]:
        rendered = dict(value)
        todo_total = int(rendered.pop("todo_total", 0) or 0)
        todo_completed = int(rendered.pop("todo_completed", 0) or 0)
        milestone_total = int(rendered.pop("milestone_total", 0) or 0)
        milestone_completed = int(rendered.pop("milestone_completed", 0) or 0)
        return {
            **rendered,
            "progress": {
                "todo_completed": todo_completed,
                "todo_total": todo_total,
                "milestone_completed": milestone_completed,
                "milestone_total": milestone_total,
            },
        }

    def list(
        self,
        *,
        status: ProjectStatus | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= MAX_PROJECTS_PER_PAGE:
            raise ValueError("project_limit_invalid")
        if type(offset) is not int or not 0 <= offset <= MAX_PROJECT_OFFSET:
            raise ValueError("project_offset_invalid")
        page = self._store.list_projects(
            status=status.value if status is not None else None,
            limit=limit,
            offset=offset,
        )
        return {
            "items": [self._with_progress(value) for value in page["items"]],
            "has_more": page["has_more"],
            "limit": limit,
            "offset": offset,
        }

    def get(self, project_id: object) -> dict[str, Any] | None:
        normalized_id = _positive_id(project_id, field="project_id")
        value = self._store.get_project(normalized_id)
        if value is None:
            return None
        milestones = value.pop("milestones")
        todos = value.pop("todos")
        progress = {
            "todo_completed": sum(1 for todo in todos if todo["completed"] == 1),
            "todo_total": len(todos),
            "milestone_completed": sum(
                1 for milestone in milestones if milestone["status"] == "completed"
            ),
            "milestone_total": len(milestones),
        }
        return {**value, "progress": progress, "milestones": milestones, "todos": todos}

    def get_page(
        self,
        project_id: object,
        *,
        milestone_limit: int = DEFAULT_PROJECT_DETAIL_ITEMS,
        milestone_offset: int = 0,
        todo_limit: int = DEFAULT_PROJECT_DETAIL_ITEMS,
        todo_offset: int = 0,
    ) -> dict[str, Any] | None:
        normalized_id = _positive_id(project_id, field="project_id")
        for name, value in (
            ("milestone_limit", milestone_limit),
            ("todo_limit", todo_limit),
        ):
            if type(value) is not int or not 1 <= value <= MAX_PROJECT_DETAIL_ITEMS:
                raise ValueError(f"project_{name}_invalid")
        for name, value in (
            ("milestone_offset", milestone_offset),
            ("todo_offset", todo_offset),
        ):
            if type(value) is not int or not 0 <= value <= MAX_PROJECT_OFFSET:
                raise ValueError(f"project_{name}_invalid")
        result = self._store.get_project_page(
            normalized_id,
            milestone_limit=milestone_limit,
            milestone_offset=milestone_offset,
            todo_limit=todo_limit,
            todo_offset=todo_offset,
        )
        if result is None:
            return None
        rendered = self._with_progress(result)
        return {
            **rendered,
            "milestone_limit": milestone_limit,
            "milestone_offset": milestone_offset,
            "todo_limit": todo_limit,
            "todo_offset": todo_offset,
        }

    def create(
        self,
        *,
        title: object,
        goal: object,
        description: object = "",
        due_at: object = None,
        data_class: object = ContextDataClass.LOCAL_ONLY.value,
    ) -> int:
        values = self.normalize_project_values(
            title=title,
            goal=goal,
            description=description,
            due_at=due_at,
        )
        if not isinstance(data_class, str):
            raise ValueError("project_data_class_invalid")
        try:
            normalized_class = ContextDataClass(data_class)
        except ValueError:
            raise ValueError("project_data_class_invalid") from None
        return self._store.insert_project(**values, data_class=normalized_class.value)

    def update(
        self,
        project_id: object,
        *,
        title: object,
        goal: object,
        description: object,
        due_at: object = None,
        expected_updated_at: str | None = None,
    ) -> bool:
        normalized_id = _positive_id(project_id, field="project_id")
        project = self.get(normalized_id)
        if project is None or project["status"] not in {"active", "paused"}:
            return False
        values = self.normalize_project_values(
            title=title,
            goal=goal,
            description=description,
            due_at=due_at,
        )
        return self._store.update_project(
            normalized_id,
            **values,
            expected_updated_at=expected_updated_at,
        )

    def change_data_class(
        self,
        project_id: object,
        data_class: object,
        *,
        expected_updated_at: str | None = None,
    ) -> bool:
        normalized_id = _positive_id(project_id, field="project_id")
        project = self.get(normalized_id)
        if project is None or project["status"] not in {"active", "paused"}:
            return False
        if not isinstance(data_class, str):
            raise ValueError("project_data_class_invalid")
        try:
            normalized_class = ContextDataClass(data_class)
        except ValueError:
            raise ValueError("project_data_class_invalid") from None
        if project.get("data_class") == normalized_class.value:
            raise ValueError("project_data_class_unchanged")
        return self._store.change_project_data_class(
            normalized_id,
            data_class=normalized_class.value,
            expected_updated_at=expected_updated_at,
        )

    def validate_transition(
        self,
        project_id: object,
        target: ProjectStatus,
    ) -> dict[str, Any]:
        project = self.get(project_id)
        if project is None:
            raise ValueError("project_not_found")
        current = ProjectStatus(project["status"])
        if target not in PROJECT_STATUS_TRANSITIONS[current]:
            raise ValueError("project_transition_invalid")
        return project

    def change_status(
        self,
        project_id: object,
        target: ProjectStatus,
        *,
        expected_updated_at: str | None = None,
    ) -> bool:
        normalized_id = _positive_id(project_id, field="project_id")
        project = self.validate_transition(normalized_id, target)
        current = ProjectStatus(project["status"])
        return self._store.change_project_status(
            normalized_id,
            from_statuses=(current.value,),
            to_status=target.value,
            expected_updated_at=expected_updated_at,
        )

    def create_milestone(
        self,
        project_id: object,
        *,
        title: object,
        sequence: object,
        due_at: object = None,
        expected_updated_at: str | None = None,
    ) -> int | None:
        normalized_id = _positive_id(project_id, field="project_id")
        project = self.get(normalized_id)
        if project is None or project["status"] not in {"active", "paused"}:
            return None
        values = self.normalize_milestone_values(
            title=title,
            sequence=sequence,
            due_at=due_at,
        )
        return self._store.insert_project_milestone(
            normalized_id,
            **values,
            expected_updated_at=expected_updated_at,
        )

    def change_milestone_status(
        self,
        project_id: object,
        milestone_id: object,
        target: MilestoneStatus,
        *,
        expected_updated_at: str | None = None,
    ) -> bool:
        normalized_project = _positive_id(project_id, field="project_id")
        normalized_milestone = _positive_id(milestone_id, field="milestone_id")
        current = self.validate_milestone_transition(
            normalized_project,
            normalized_milestone,
            target,
        )
        return self._store.change_project_milestone_status(
            normalized_project,
            normalized_milestone,
            from_status=current.value,
            to_status=target.value,
            expected_updated_at=expected_updated_at,
        )

    def validate_milestone_transition(
        self,
        project_id: object,
        milestone_id: object,
        target: MilestoneStatus,
    ) -> MilestoneStatus:
        normalized_project = _positive_id(project_id, field="project_id")
        normalized_milestone = _positive_id(milestone_id, field="milestone_id")
        project = self.get(normalized_project)
        if project is None or project["status"] not in {"active", "paused"}:
            raise ValueError("project_not_mutable")
        milestone = next(
            (item for item in project["milestones"] if item["id"] == normalized_milestone),
            None,
        )
        if milestone is None:
            raise ValueError("milestone_not_found")
        current = MilestoneStatus(milestone["status"])
        if current is target:
            raise ValueError("milestone_transition_invalid")
        return current

    def validate_link(
        self,
        project_id: object,
        todo_id: object,
        milestone_id: object = None,
    ) -> tuple[int, int, int | None]:
        normalized_project = _positive_id(project_id, field="project_id")
        normalized_todo = _positive_id(todo_id, field="todo_id")
        normalized_milestone = (
            None if milestone_id is None else _positive_id(milestone_id, field="milestone_id")
        )
        project = self.get(normalized_project)
        if project is None or project["status"] not in {"active", "paused"}:
            raise ValueError("project_not_mutable")
        if normalized_milestone is not None and not any(
            item["id"] == normalized_milestone for item in project["milestones"]
        ):
            raise ValueError("milestone_not_found")
        if self._store.get_todo(normalized_todo) is None:
            raise ValueError("todo_not_found")
        return normalized_project, normalized_todo, normalized_milestone

    def link_todo(
        self,
        project_id: object,
        todo_id: object,
        milestone_id: object = None,
        *,
        expected_updated_at: str | None = None,
    ) -> bool:
        try:
            normalized_project, normalized_todo, normalized_milestone = self.validate_link(
                project_id,
                todo_id,
                milestone_id,
            )
        except ValueError:
            return False
        return self._store.link_todo_to_project(
            normalized_project,
            normalized_todo,
            normalized_milestone,
            expected_updated_at=expected_updated_at,
        )


__all__ = [
    "MAX_MILESTONE_TITLE_CHARS",
    "MAX_PROJECT_DESCRIPTION_CHARS",
    "MAX_PROJECT_GOAL_CHARS",
    "MAX_PROJECT_OFFSET",
    "MAX_PROJECT_TITLE_CHARS",
    "MAX_PROJECTS_PER_PAGE",
    "MilestoneStatus",
    "PROJECT_STATUS_TRANSITIONS",
    "ProjectService",
    "ProjectStatus",
]
