"""Bounded deterministic reads for the local secretary integration."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.memory.repositories.project import ProjectSchemaUnavailableError
from src.memory.store import DataStore
from src.services.notes import NotesService
from src.services.projects import ProjectService
from src.services.todos import TodoService, TodoStatus

MAX_SECRETARY_TEXT_CHARS = 32_000
MAX_SECRETARY_MEMORY_EXCERPT_CHARS = 500


class SecretaryReadError(ValueError):
    """Safe read failure containing only a stable error code."""


ListWorkResults = Callable[..., Awaitable[dict[str, Any]]]
GetWorkResult = Callable[[str], Awaitable[dict[str, Any]]]
ListPendingProposals = Callable[[], Sequence[Any]]

_WORKFLOW_TITLES = {
    "email_draft": "Bản nháp email",
    "knowledge_answer": "Câu trả lời từ kiến thức",
    "language_practice": "Kết quả luyện ngoại ngữ",
    "learning_plan": "Kế hoạch từ cố vấn",
    "personal_research": "Kết quả nghiên cứu cá nhân",
    "public_research": "Kết quả nghiên cứu",
}
_ACTION_ITEM_KEYS = (
    "action_items",
    "next_steps",
    "recommended_actions",
    "practice_tasks",
    "activities",
)
_SUMMARY_KEYS = ("summary", "overview", "answer", "subject", "title")
_TERMINAL_WORK_RESULT_STATES = frozenset({"completed", "failed", "needs_review"})
_MAX_SUGGESTIONS = 40


def _without_paths(value: dict[str, Any]) -> dict[str, Any]:
    return {
        key: item
        for key, item in value.items()
        if key not in {"file_path", "path", "absolute_path", "embedding"}
    }


def _bounded_content(value: object, *, maximum: int) -> str:
    if not isinstance(value, str):
        return ""
    return value[:maximum]


class SecretaryReadService:
    """Compose existing canonical read owners without adding write authority."""

    def __init__(
        self,
        store: DataStore,
        notes: NotesService,
        list_work_results: ListWorkResults,
        get_work_result: GetWorkResult | None = None,
        list_pending_proposals: ListPendingProposals | None = None,
    ) -> None:
        self._store = store
        self._notes = notes
        self._list_work_results = list_work_results
        self._get_work_result = get_work_result
        self._list_pending_proposals = list_pending_proposals or (lambda: ())

    @staticmethod
    def _work_result_summary(result: object, *, state: str) -> str:
        if isinstance(result, Mapping):
            for key in _SUMMARY_KEYS:
                value = result.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()[:500]
        return {
            "completed": "Đã hoàn thành và sẵn sàng để xem lại.",
            "failed": "Không hoàn thành; cần xem mã lỗi an toàn.",
            "needs_review": "Cần người dùng xem lại trước khi tiếp tục.",
        }[state]

    @classmethod
    def _action_items(cls, value: object) -> tuple[str, ...]:
        found: list[str] = []

        def visit(current: object, *, key: str | None = None, depth: int = 0) -> None:
            if depth > 4 or len(found) >= 8:
                return
            if isinstance(current, Mapping):
                for child_key in sorted(current):
                    child = current[child_key]
                    if child_key in _ACTION_ITEM_KEYS:
                        visit(child, key=child_key, depth=depth + 1)
                    elif child_key in {"stages", "sections"}:
                        visit(child, depth=depth + 1)
                return
            if isinstance(current, list):
                for child in current[:8]:
                    visit(child, key=key, depth=depth + 1)
                return
            if key in _ACTION_ITEM_KEYS and isinstance(current, str):
                normalized = current.strip()
                if 1 <= len(normalized) <= 500 and normalized not in found:
                    found.append(normalized)

        visit(value)
        return tuple(found)

    def _normalize_work_result(
        self,
        raw: Mapping[str, Any],
        *,
        execution: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        execution_id = raw.get("execution_id")
        state = raw.get("state")
        workflow = raw.get("workflow")
        channel = raw.get("execution_channel")
        if (
            not isinstance(execution_id, str)
            or len(execution_id) != 32
            or any(character not in "0123456789abcdef" for character in execution_id)
            or state not in _TERMINAL_WORK_RESULT_STATES
            or not isinstance(workflow, str)
            or workflow not in _WORKFLOW_TITLES
            or not isinstance(channel, str)
            or channel not in {"local", "cloud", "manual"}
        ):
            raise SecretaryReadError("secretary_work_results_unavailable")
        result = execution.get("result") if isinstance(execution, Mapping) else None
        if state == "completed" and execution is not None and not isinstance(result, Mapping):
            raise SecretaryReadError("secretary_work_results_unavailable")
        note_slug = f"specialist-{execution_id}"
        note = self._store.get_note_by_slug(note_slug)
        relations = {
            "execution_id": execution_id,
            "knowledge_note": note_slug if note is not None else None,
        }
        providers = {
            ("email_draft", "local"): ("ollama_local_email_draft", "qwen2.5:3b-instruct"),
            ("knowledge_answer", "local"): (
                "ollama_local_knowledge_answer",
                "qwen2.5:3b-instruct",
            ),
            ("language_practice", "local"): (
                "ollama_local_language_coach",
                "qwen2.5:3b-instruct",
            ),
            ("learning_plan", "local"): ("ollama_local_mentor", "qwen2.5:3b-instruct"),
            ("personal_research", "local"): (
                "orchestrator_personal_research",
                "provider_neutral",
            ),
            ("public_research", "cloud"): (
                "openai_responses_api",
                "gpt-5-mini-2025-08-07",
            ),
        }
        provider_id, model_id = providers.get(
            (workflow, channel),
            ("chatgpt_manual", "user_selected_unverified"),
        )
        return {
            "schema_version": "assistant_work_result.v1",
            "title": _WORKFLOW_TITLES[workflow],
            "summary": self._work_result_summary(result, state=state),
            "status": state,
            "provenance": {
                "workflow": workflow,
                "execution_channel": channel,
                "provider_id": raw.get("provider_id") or provider_id,
                "model_id": raw.get("model_id") or model_id,
            },
            "relations": relations,
            "action_items": list(self._action_items(result)),
            "created_at": raw.get("created_at"),
            "updated_at": raw.get("updated_at"),
            "error_code": raw.get("error_code") or raw.get("failure_code"),
        }

    def get_today(self, *, local_date: date, timezone_name: str) -> dict[str, Any]:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise SecretaryReadError("secretary_timezone_invalid") from None
        start = datetime.combine(local_date, time.min, tzinfo=timezone)
        end = datetime.combine(local_date, time.max, tzinfo=timezone)
        events = self._store.list_calendar_event_page(
            start_from=start.isoformat(),
            start_to=end.isoformat(),
            limit=25,
            offset=0,
        )
        todos = TodoService(self._store).list(status=TodoStatus.ACTIVE)
        due_today = [
            _without_paths(item)
            for item in todos
            if isinstance(item.get("due_at"), str) and item["due_at"][:10] == local_date.isoformat()
        ][:25]
        briefing = self._store.get_morning_briefing(local_date.isoformat(), timezone_name)
        return {
            "date": local_date.isoformat(),
            "timezone": timezone_name,
            "todos": due_today,
            "calendar": [
                {
                    key: item.get(key)
                    for key in ("id", "title", "start_at", "end_at", "location", "source")
                }
                for item in events
            ],
            "briefing": (
                {
                    key: briefing.get(key)
                    for key in (
                        "local_date",
                        "timezone",
                        "event_count",
                        "upcoming_count",
                        "first_upcoming_at",
                    )
                }
                if briefing is not None
                else None
            ),
        }

    def search_memory(self, query: str, *, limit: int) -> dict[str, Any]:
        normalized = query.strip()
        if not 1 <= len(normalized) <= 500 or not 1 <= limit <= 20:
            raise SecretaryReadError("secretary_memory_query_invalid")
        items = self._store.search_memories_literal(normalized, limit=limit)
        return {
            "items": [
                {
                    "id": item["id"],
                    "category": item["category"],
                    "excerpt": _bounded_content(
                        item["content"], maximum=MAX_SECRETARY_MEMORY_EXCERPT_CHARS
                    ),
                    "created_at": item["created_at"],
                }
                for item in items
            ],
            "limit": limit,
            "truncated": len(items) == limit,
        }

    def get_project_context(self, project_id: int, *, item_limit: int) -> dict[str, Any] | None:
        if type(project_id) is not int or project_id <= 0 or not 1 <= item_limit <= 50:
            raise SecretaryReadError("secretary_project_query_invalid")
        project = ProjectService(self._store).get_page(
            project_id,
            milestone_limit=item_limit,
            milestone_offset=0,
            todo_limit=item_limit,
            todo_offset=0,
        )
        return _without_paths(project) if project is not None else None

    def get_todos(self, *, status: TodoStatus, limit: int, offset: int) -> dict[str, Any]:
        if not 1 <= limit <= 50 or not 0 <= offset <= 10_000:
            raise SecretaryReadError("secretary_todo_query_invalid")
        all_items = TodoService(self._store).list(status=status)
        page = all_items[offset : offset + limit + 1]
        return {
            "items": [_without_paths(item) for item in page[:limit]],
            "limit": limit,
            "offset": offset,
            "has_more": len(page) > limit,
        }

    def get_note(self, slug: str) -> dict[str, Any] | None:
        note = self._notes.get(slug)
        if note is None:
            return None
        public = _without_paths(note)
        public["content"] = _bounded_content(
            public.get("content"), maximum=MAX_SECRETARY_TEXT_CHARS
        )
        public["truncated"] = len(str(note.get("content") or "")) > MAX_SECRETARY_TEXT_CHARS
        return public

    async def get_recent_work_results(
        self,
        *,
        state: str | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        if state not in {None, "completed", "failed", "needs_review"}:
            raise SecretaryReadError("secretary_work_result_state_invalid")
        if not 1 <= limit <= 20 or not 0 <= offset <= 10_000:
            raise SecretaryReadError("secretary_work_result_query_invalid")
        value = await self._list_work_results(state=state, limit=limit, offset=offset)
        raw_items = value.get("items") if isinstance(value, dict) else None
        if not isinstance(raw_items, list):
            raise SecretaryReadError("secretary_work_results_unavailable")
        items: list[dict[str, Any]] = []
        for raw in raw_items[:limit]:
            if not isinstance(raw, dict):
                raise SecretaryReadError("secretary_work_results_unavailable")
            if raw.get("state") not in _TERMINAL_WORK_RESULT_STATES:
                continue
            execution_id = raw.get("execution_id")
            if (
                not isinstance(execution_id, str)
                or len(execution_id) != 32
                or any(character not in "0123456789abcdef" for character in execution_id)
            ):
                raise SecretaryReadError("secretary_work_results_unavailable")
            execution = None
            if raw.get("state") == "completed" and self._get_work_result is not None:
                try:
                    execution = await self._get_work_result(execution_id)
                except Exception as error:
                    raise SecretaryReadError("secretary_work_results_unavailable") from error
            items.append(self._normalize_work_result(raw, execution=execution))
        return {
            "items": items,
            "limit": limit,
            "offset": offset,
            "has_more": bool(value.get("has_more")),
        }

    async def get_daily_briefing(
        self,
        *,
        local_date: date,
        timezone_name: str,
        generated_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Build one bounded canonical briefing without writing or notifying."""

        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise SecretaryReadError("secretary_timezone_invalid") from None
        current = generated_at or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise SecretaryReadError("secretary_generated_at_invalid")
        suggestions = await self.get_suggestions(
            local_date=local_date,
            timezone_name=timezone_name,
        )
        work_page = await self.get_recent_work_results(state=None, limit=20, offset=0)
        suggestion_items = suggestions["items"]
        day_start = datetime.combine(local_date, time.min, tzinfo=zone)
        day_end = day_start + timedelta(days=1)

        def is_new(item: Mapping[str, Any]) -> bool:
            raw = item.get("updated_at") or item.get("created_at")
            if not isinstance(raw, str):
                return False
            try:
                value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                return False
            if value.tzinfo is None or value.utcoffset() is None:
                return False
            local = value.astimezone(zone)
            return day_start <= local < day_end

        categories = {
            "due_or_overdue": [
                item
                for item in suggestion_items
                if item["kind"] in {"overdue_todo", "upcoming_todo"}
            ][:20],
            "projects_missing_next_action": [
                item for item in suggestion_items if item["kind"] == "project_missing_next_step"
            ][:20],
            "new_work_results": [item for item in work_page["items"] if is_new(item)][:20],
            "research_needs_review": [
                item
                for item in work_page["items"]
                if item["status"] == "needs_review"
                and item["provenance"]["workflow"] == "public_research"
            ][:20],
            "pending_proposals": [
                item for item in suggestion_items if item["kind"] == "pending_decision"
            ][:20],
        }
        canonical = {
            "date": local_date.isoformat(),
            "timezone": timezone_name,
            "categories": categories,
        }
        encoded = json.dumps(
            canonical,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return {
            "schema_version": "assistant_daily_briefing.v1",
            **canonical,
            "suggestions": suggestion_items,
            "work_results": work_page["items"],
            "generated_at": current.astimezone(timezone.utc).isoformat(),
            "fresh_until": (current.astimezone(timezone.utc) + timedelta(minutes=15)).isoformat(),
            "canonical_fingerprint": hashlib.sha256(encoded).hexdigest(),
        }

    @staticmethod
    def _suggestion_id(kind: str, source: Mapping[str, Any]) -> str:
        encoded = json.dumps(
            [kind, source], ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()[:32]

    @classmethod
    def _suggestion(
        cls,
        kind: str,
        *,
        title: str,
        summary: str,
        priority: str,
        source: dict[str, Any],
        proposal: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        suggestion_id = cls._suggestion_id(kind, source)
        if proposal is not None:
            proposal = {
                **proposal,
                "payload": {
                    "client_request_id": suggestion_id,
                    "data_class": "local_only",
                    **proposal["payload"],
                },
            }
        return {
            "id": suggestion_id,
            "kind": kind,
            "title": title[:180],
            "summary": summary[:500],
            "priority": priority,
            "source": source,
            "proposal": proposal,
        }

    async def get_suggestions(
        self,
        *,
        local_date: date,
        timezone_name: str,
    ) -> dict[str, Any]:
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise SecretaryReadError("secretary_timezone_invalid") from None
        day_start = datetime.combine(local_date, time.min, tzinfo=timezone)
        upcoming_end = (
            datetime.combine(local_date, time.max, tzinfo=timezone).timestamp() + 3 * 86400
        )
        items: list[dict[str, Any]] = []

        todos = TodoService(self._store).list(status=TodoStatus.ACTIVE)
        for todo in sorted(todos, key=lambda value: (str(value.get("due_at") or "~"), value["id"])):
            due_at = todo.get("due_at")
            if not isinstance(due_at, str):
                continue
            try:
                due = datetime.fromisoformat(due_at)
            except ValueError:
                continue
            if due.tzinfo is None:
                continue
            source = {
                "type": "todo",
                "id": todo["id"],
                "revision": todo.get("metadata_updated_at") or todo.get("created_at"),
            }
            if due < day_start:
                items.append(
                    self._suggestion(
                        "overdue_todo",
                        title=f"Quá hạn: {todo['title']}",
                        summary="Việc này đã qua hạn và vẫn đang mở.",
                        priority="high",
                        source=source,
                    )
                )
            elif due.timestamp() <= upcoming_end:
                items.append(
                    self._suggestion(
                        "upcoming_todo",
                        title=f"Sắp đến hạn: {todo['title']}",
                        summary="Việc này đến hạn trong ba ngày tới.",
                        priority="medium",
                        source=source,
                    )
                )

        try:
            projects = ProjectService(self._store).list(limit=50, offset=0)["items"]
        except (ProjectSchemaUnavailableError, ValueError):
            projects = []
        for project in projects:
            if project.get("status") not in {"active", "paused"}:
                continue
            progress = project.get("progress") or {}
            has_open_todo = int(progress.get("todo_total") or 0) > int(
                progress.get("todo_completed") or 0
            )
            has_open_milestone = int(progress.get("milestone_total") or 0) > int(
                progress.get("milestone_completed") or 0
            )
            if has_open_todo or has_open_milestone:
                continue
            source = {"type": "project", "id": project["id"], "revision": project.get("updated_at")}
            title = f"Xác định bước tiếp theo: {project['title']}"
            items.append(
                self._suggestion(
                    "project_missing_next_step",
                    title=title,
                    summary="Mục tiêu chưa có cột mốc hoặc việc liên quan.",
                    priority="medium",
                    source=source,
                    proposal={
                        "kind": "todo",
                        "payload": {
                            "title": title,
                            "description": f"Đề xuất từ Project #{project['id']}.",
                        },
                    },
                )
            )

        work_page = await self.get_recent_work_results(state="completed", limit=20, offset=0)
        for work in work_page["items"]:
            for action in work["action_items"][:1]:
                source = {
                    "type": "work_result",
                    "id": work["relations"]["execution_id"],
                    "revision": work.get("updated_at"),
                }
                items.append(
                    self._suggestion(
                        "work_result_action_item",
                        title=action,
                        summary=f"Hành động được rút ra theo cấu trúc từ {work['title']}.",
                        priority="medium",
                        source=source,
                        proposal={
                            "kind": "todo",
                            "payload": {
                                "title": action[:256],
                                "description": f"Nguồn Work Result {work['relations']['execution_id']}.",
                            },
                        },
                    )
                )

        for pending in self._list_pending_proposals():
            session_id = getattr(pending, "session_id", None)
            preview = getattr(pending, "pending_approval", None)
            if not isinstance(session_id, str) or not isinstance(preview, Mapping):
                raise SecretaryReadError("secretary_pending_proposal_invalid")
            action_id = preview.get("id")
            presentation = preview.get("presentation")
            if not isinstance(action_id, str) or not isinstance(presentation, Mapping):
                raise SecretaryReadError("secretary_pending_proposal_invalid")
            source = {"type": "proposal", "id": action_id, "revision": session_id}
            items.append(
                self._suggestion(
                    "pending_decision",
                    title=str(presentation.get("title") or "Đề xuất đang chờ"),
                    summary="Đề xuất đang chờ bạn cho phép một lần hoặc từ chối.",
                    priority="high",
                    source=source,
                )
            )

        priority_order = {"high": 0, "medium": 1, "low": 2}
        items.sort(key=lambda item: (priority_order[item["priority"]], item["kind"], item["id"]))
        return {
            "schema_version": "assistant_secretary_suggestions.v1",
            "date": local_date.isoformat(),
            "timezone": timezone_name,
            "items": items[:_MAX_SUGGESTIONS],
            "truncated": len(items) > _MAX_SUGGESTIONS,
        }


__all__ = ["SecretaryReadError", "SecretaryReadService"]
