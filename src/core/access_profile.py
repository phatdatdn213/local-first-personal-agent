"""Deterministic HTTP access-profile policy.

The active profile is server-owned configuration.  Request headers, including
reverse-proxy or Tailscale identity headers, never select or expand it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path


class AccessProfile(StrEnum):
    LOCAL_FULL = "local_full"
    TAILNET_READ_ONLY = "tailnet_read_only"
    TAILNET_TODO_WRITE = "tailnet_todo_write"
    TAILNET_WORK_WRITE = "tailnet_work_write"


class RouteCategory(StrEnum):
    STATIC = "static"
    HEALTH = "health"
    DOMAIN_READ = "domain_read"
    ADVISORY_MODEL = "advisory_model"
    PROPOSAL = "proposal"
    WRITE = "write"
    DELETE = "delete"


ACCESS_PROFILE_DENIED = "access_profile_denied"
REMOTE_ALWAYS_ALLOW_DENIED = "remote_always_allow_denied"
TAILNET_API_KEY_LENGTH = 32
_HEX_CHARACTERS = frozenset("0123456789abcdef")
_LOCAL_INBOX_ACTIONS = frozenset(
    {
        "capture_inbox_item",
        "review_inbox_item",
        "archive_inbox_item",
        "convert_inbox_to_todo",
        "convert_inbox_to_note",
        "link_inbox_to_project",
    }
)
_REMOTE_INBOX_ACTIONS = frozenset(
    {
        "capture_inbox_item",
        "review_inbox_item",
        "archive_inbox_item",
        "convert_inbox_to_todo",
        "convert_inbox_to_note",
        "link_inbox_to_project",
    }
)
_REMOTE_TODO_ACTIONS = frozenset(
    {
        "create_todo",
        "update_todo",
        "complete_todo",
        "archive_todo",
        "restore_todo",
    }
)
_REMOTE_CALENDAR_ACTIONS = frozenset(
    {
        "create_local_calendar_event",
        "update_local_calendar_event",
        "delete_local_calendar_event",
    }
)
_REMOTE_ACTIVITY_ACTIONS = frozenset(
    {"record_focus_session", "set_daily_focus_target", "clear_daily_focus_target"}
)


def is_tailnet_api_key(value: object) -> bool:
    """Accept only the exact server-key shape used by remote read-only access."""

    return (
        isinstance(value, str)
        and len(value) == TAILNET_API_KEY_LENGTH
        and all(character in _HEX_CHARACTERS for character in value)
    )


def inbox_action_allowed(profile: AccessProfile, action: object) -> bool:
    """Select exact Inbox discriminators before interface canonical reads."""

    if not isinstance(action, str):
        return False
    if profile is AccessProfile.LOCAL_FULL:
        return action in _LOCAL_INBOX_ACTIONS
    if profile is AccessProfile.TAILNET_WORK_WRITE:
        return action in _REMOTE_INBOX_ACTIONS
    return False


def todo_action_allowed(profile: AccessProfile, action: object) -> bool:
    if not isinstance(action, str):
        return False
    if profile is AccessProfile.TAILNET_TODO_WRITE:
        return action == "create_todo"
    if profile is AccessProfile.TAILNET_WORK_WRITE:
        return action in _REMOTE_TODO_ACTIONS
    return profile is AccessProfile.LOCAL_FULL


def calendar_action_allowed(profile: AccessProfile, action: object) -> bool:
    if not isinstance(action, str):
        return False
    if profile is AccessProfile.TAILNET_WORK_WRITE:
        return action in _REMOTE_CALENDAR_ACTIONS
    return profile is AccessProfile.LOCAL_FULL


def activity_action_allowed(profile: AccessProfile, action: object) -> bool:
    if not isinstance(action, str):
        return False
    if profile is AccessProfile.TAILNET_WORK_WRITE:
        return action in _REMOTE_ACTIVITY_ACTIONS
    return profile is AccessProfile.LOCAL_FULL


@dataclass(frozen=True, slots=True)
class RouteContract:
    method: str
    path_template: str
    category: RouteCategory
    tailnet_read_only: bool = False
    tailnet_todo_write: bool = False
    tailnet_work_shared: bool = False
    tailnet_work_project_write: bool = False
    tailnet_work_calendar_write: bool = False
    tailnet_work_activity_read: bool = False
    tailnet_work_activity_write: bool = False
    tailnet_work_todo_write: bool = False
    tailnet_work_briefing_read: bool = False
    tailnet_work_scheduled_read: bool = False
    tailnet_work_inbox_read: bool = False
    tailnet_work_inbox_capture: bool = False
    tailnet_work_notes_read: bool = False
    tailnet_work_local_ai_status_read: bool = False
    tailnet_work_secretary: bool = False
    tailnet_work_research_read: bool = False

    def __post_init__(self) -> None:
        if self.method not in {"GET", "HEAD", "POST", "DELETE"}:
            raise ValueError("access_profile_method_invalid")
        if not self.path_template.startswith("/") or "*" in self.path_template:
            raise ValueError("access_profile_path_invalid")


@dataclass(frozen=True, slots=True)
class DomainMutationInventory:
    """Exact current and planned mutation routes for one remote-write domain."""

    domain: str
    direct_routes: tuple[tuple[str, str], ...]
    chat_dependent_routes: tuple[tuple[str, str], ...]
    planned_direct_routes: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        routes = self.direct_routes + self.chat_dependent_routes + self.planned_direct_routes
        if (
            not self.domain
            or any(method not in {"POST", "DELETE"} for method, _ in routes)
            or any(not path.startswith("/") or "*" in path for _, path in routes)
        ):
            raise ValueError("domain_mutation_inventory_invalid")


WORK_WRITE_DOMAIN_INVENTORY: tuple[DomainMutationInventory, ...] = (
    DomainMutationInventory(
        domain="projects",
        direct_routes=(("POST", "/projects/actions"),),
        chat_dependent_routes=(),
    ),
    DomainMutationInventory(
        domain="calendar_local",
        direct_routes=(("POST", "/calendar/actions"),),
        chat_dependent_routes=(("POST", "/chat"),),
    ),
)


def _route(
    method: str,
    path: str,
    category: RouteCategory,
    *,
    tailnet_read_only: bool = False,
    tailnet_todo_write: bool = False,
    tailnet_work_shared: bool = False,
    tailnet_work_project_write: bool = False,
    tailnet_work_calendar_write: bool = False,
    tailnet_work_activity_read: bool = False,
    tailnet_work_activity_write: bool = False,
    tailnet_work_todo_write: bool = False,
    tailnet_work_briefing_read: bool = False,
    tailnet_work_scheduled_read: bool = False,
    tailnet_work_inbox_read: bool = False,
    tailnet_work_inbox_capture: bool = False,
    tailnet_work_notes_read: bool = False,
    tailnet_work_local_ai_status_read: bool = False,
    tailnet_work_secretary: bool = False,
    tailnet_work_research_read: bool = False,
) -> RouteContract:
    return RouteContract(
        method,
        path,
        category,
        tailnet_read_only,
        tailnet_todo_write,
        tailnet_work_shared,
        tailnet_work_project_write,
        tailnet_work_calendar_write,
        tailnet_work_activity_read,
        tailnet_work_activity_write,
        tailnet_work_todo_write,
        tailnet_work_briefing_read,
        tailnet_work_scheduled_read,
        tailnet_work_inbox_read,
        tailnet_work_inbox_capture,
        tailnet_work_notes_read,
        tailnet_work_local_ai_status_read,
        tailnet_work_secretary,
        tailnet_work_research_read,
    )


# Exact application-route inventory.  A new method/path is denied until this
# matrix and its inventory test are deliberately updated.
APPLICATION_ROUTE_MATRIX: tuple[RouteContract, ...] = (
    _route("GET", "/openapi.json", RouteCategory.STATIC),
    _route("HEAD", "/openapi.json", RouteCategory.STATIC),
    _route("GET", "/docs", RouteCategory.STATIC),
    _route("HEAD", "/docs", RouteCategory.STATIC),
    _route("GET", "/docs/oauth2-redirect", RouteCategory.STATIC),
    _route("HEAD", "/docs/oauth2-redirect", RouteCategory.STATIC),
    _route("GET", "/redoc", RouteCategory.STATIC),
    _route("HEAD", "/redoc", RouteCategory.STATIC),
    _route("GET", "/health", RouteCategory.HEALTH, tailnet_read_only=True),
    _route("GET", "/dashboard", RouteCategory.STATIC, tailnet_read_only=True),
    _route("GET", "/life-journey/work", RouteCategory.DOMAIN_READ, tailnet_work_shared=True),
    _route("GET", "/access-capabilities", RouteCategory.DOMAIN_READ, tailnet_read_only=True),
    _route("POST", "/chat", RouteCategory.ADVISORY_MODEL),
    _route(
        "GET",
        "/approvals",
        RouteCategory.DOMAIN_READ,
        tailnet_todo_write=True,
        tailnet_work_shared=True,
    ),
    _route(
        "POST",
        "/approvals/{action_id}/approve",
        RouteCategory.WRITE,
        tailnet_todo_write=True,
        tailnet_work_shared=True,
    ),
    _route(
        "POST",
        "/approvals/{action_id}/reject",
        RouteCategory.WRITE,
        tailnet_todo_write=True,
        tailnet_work_shared=True,
    ),
    _route("DELETE", "/session", RouteCategory.DELETE),
    _route("GET", "/approval-grants", RouteCategory.DOMAIN_READ),
    _route("DELETE", "/approval-grants/{tool_name}", RouteCategory.DELETE),
    _route("GET", "/todos", RouteCategory.DOMAIN_READ, tailnet_read_only=True),
    _route(
        "POST",
        "/todos/proposals",
        RouteCategory.PROPOSAL,
        tailnet_todo_write=True,
        tailnet_work_todo_write=True,
    ),
    _route(
        "POST",
        "/orchestrator/cloud/handoffs/{execution_id}/mentor-todo-proposals",
        RouteCategory.PROPOSAL,
    ),
    _route(
        "POST",
        "/orchestrator/cloud/handoffs/{execution_id}/knowledge-proposal",
        RouteCategory.PROPOSAL,
        tailnet_work_shared=True,
    ),
    _route("GET", "/memories", RouteCategory.DOMAIN_READ),
    _route("GET", "/profile", RouteCategory.DOMAIN_READ),
    _route("GET", "/notes", RouteCategory.DOMAIN_READ, tailnet_work_notes_read=True),
    _route("GET", "/workspace-vaults", RouteCategory.DOMAIN_READ),
    _route("POST", "/workspace-vaults/reminders", RouteCategory.PROPOSAL),
    _route(
        "GET",
        "/notes/vault-health",
        RouteCategory.DOMAIN_READ,
        tailnet_work_notes_read=True,
    ),
    _route(
        "POST",
        "/notes/actions",
        RouteCategory.PROPOSAL,
        tailnet_work_shared=True,
    ),
    _route(
        "GET",
        "/notes/{slug}",
        RouteCategory.DOMAIN_READ,
        tailnet_work_notes_read=True,
    ),
    _route("GET", "/calendar", RouteCategory.DOMAIN_READ, tailnet_read_only=True),
    _route(
        "POST",
        "/calendar/actions",
        RouteCategory.PROPOSAL,
        tailnet_work_calendar_write=True,
    ),
    _route(
        "GET",
        "/morning-briefings",
        RouteCategory.DOMAIN_READ,
        tailnet_work_briefing_read=True,
    ),
    _route(
        "GET",
        "/scheduled",
        RouteCategory.DOMAIN_READ,
        tailnet_work_scheduled_read=True,
    ),
    _route("GET", "/tools", RouteCategory.DOMAIN_READ),
    _route(
        "GET",
        "/orchestrator/cloud/status",
        RouteCategory.DOMAIN_READ,
        tailnet_work_local_ai_status_read=True,
    ),
    _route("POST", "/orchestrator/cloud/handoffs", RouteCategory.ADVISORY_MODEL),
    _route(
        "GET",
        "/orchestrator/cloud/handoffs/{execution_id}",
        RouteCategory.DOMAIN_READ,
    ),
    # The review projection contains lifecycle metadata only.
    _route(
        "GET",
        "/orchestrator/cloud/executions",
        RouteCategory.DOMAIN_READ,
        tailnet_work_shared=True,
    ),
    _route(
        "GET",
        "/orchestrator/cloud/executions/{execution_id}",
        RouteCategory.DOMAIN_READ,
        tailnet_work_shared=True,
    ),
    _route(
        "POST",
        "/orchestrator/cloud/handoffs/{execution_id}/result",
        RouteCategory.WRITE,
    ),
    _route(
        "GET",
        "/orchestrator/cloud/handoffs/{execution_id}/mentor-project-execution",
        RouteCategory.DOMAIN_READ,
    ),
    _route(
        "POST",
        "/orchestrator/cloud/handoffs/{execution_id}/mentor-project-execution/actions",
        RouteCategory.PROPOSAL,
    ),
    _route(
        "POST",
        "/research-notes/search",
        RouteCategory.DOMAIN_READ,
        tailnet_work_research_read=True,
    ),
    _route(
        "GET",
        "/research-notes/{note_id}",
        RouteCategory.DOMAIN_READ,
        tailnet_work_research_read=True,
    ),
    _route("POST", "/knowledge-search", RouteCategory.ADVISORY_MODEL),
    _route(
        "GET",
        "/ask-my-knowledge/status",
        RouteCategory.DOMAIN_READ,
        tailnet_work_local_ai_status_read=True,
    ),
    _route("POST", "/ask-my-knowledge/answers", RouteCategory.ADVISORY_MODEL),
    _route(
        "GET",
        "/projects/schema-status",
        RouteCategory.DOMAIN_READ,
        tailnet_read_only=True,
    ),
    _route("GET", "/projects", RouteCategory.DOMAIN_READ, tailnet_read_only=True),
    _route(
        "GET",
        "/projects/{project_id}",
        RouteCategory.DOMAIN_READ,
        tailnet_read_only=True,
    ),
    _route(
        "POST",
        "/projects/actions",
        RouteCategory.PROPOSAL,
        tailnet_work_project_write=True,
    ),
    _route(
        "GET",
        "/activity-history/schema-status",
        RouteCategory.DOMAIN_READ,
        tailnet_work_activity_read=True,
    ),
    _route(
        "GET",
        "/activity-history/review",
        RouteCategory.DOMAIN_READ,
        tailnet_work_activity_read=True,
    ),
    _route(
        "POST",
        "/activity-history/actions",
        RouteCategory.PROPOSAL,
        tailnet_work_activity_write=True,
    ),
    _route("GET", "/inbox/schema-status", RouteCategory.DOMAIN_READ, tailnet_work_inbox_read=True),
    _route("GET", "/inbox", RouteCategory.DOMAIN_READ, tailnet_work_inbox_read=True),
    _route("GET", "/inbox/{item_id}", RouteCategory.DOMAIN_READ, tailnet_work_inbox_read=True),
    _route("POST", "/inbox/actions", RouteCategory.PROPOSAL, tailnet_work_inbox_capture=True),
    _route("GET", "/secretary/today", RouteCategory.DOMAIN_READ, tailnet_work_secretary=True),
    _route(
        "POST",
        "/secretary/memory/search",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/projects/{project_id}",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route("GET", "/secretary/todos", RouteCategory.DOMAIN_READ, tailnet_work_secretary=True),
    _route(
        "GET",
        "/secretary/notes/{slug}",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/work-results",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/suggestions",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/automation/daily-briefing",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/automation/status",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/automation/triggers",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "GET",
        "/secretary/proposals",
        RouteCategory.DOMAIN_READ,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/proposals/capture",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/proposals/todo",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/proposals/project",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/proposals/note",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/proposals/work-result",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/context-packages/preview",
        RouteCategory.PROPOSAL,
        tailnet_work_secretary=True,
    ),
    _route(
        "POST",
        "/secretary/context-packages/consume",
        RouteCategory.WRITE,
        tailnet_work_secretary=True,
    ),
)


def static_asset_route_matrix(static_dir: Path) -> tuple[RouteContract, ...]:
    """Expand the StaticFiles mount into exact, code-owned file paths."""

    return tuple(
        RouteContract(
            method,
            f"/static/{path.relative_to(static_dir).as_posix()}",
            RouteCategory.STATIC,
            tailnet_read_only=True,
        )
        for path in sorted(static_dir.rglob("*"))
        if path.is_file() and not path.is_symlink()
        for method in ("GET", "HEAD")
    )


def build_route_matrix(
    static_dir: Path,
    *,
    personal_os_enabled: bool = False,
    data_deletion_enabled: bool = False,
    tailnet_local_chat_enabled: bool = False,
    workspace_todo_sync_enabled: bool = False,
    food_progress_enabled: bool = False,
    todo_repeat_rules_enabled: bool = False,
) -> tuple[RouteContract, ...]:
    matrix = APPLICATION_ROUTE_MATRIX + static_asset_route_matrix(static_dir)
    if todo_repeat_rules_enabled:
        matrix += (
            _route(
                "GET", "/todos/repeat-rules", RouteCategory.DOMAIN_READ, tailnet_work_shared=True
            ),
        )
    if workspace_todo_sync_enabled:
        matrix += (
            _route(
                "GET",
                "/workspace-todo-proposals",
                RouteCategory.DOMAIN_READ,
                tailnet_work_shared=True,
            ),
        )
    if food_progress_enabled:
        matrix += (
            _route(
                "GET", "/workspace-food-progress", RouteCategory.DOMAIN_READ, tailnet_work_shared=True
            ),
        )
    if tailnet_local_chat_enabled:
        matrix = tuple(
            replace(route, tailnet_work_shared=True)
            if (route.method, route.path_template) in {("POST", "/chat"), ("DELETE", "/session")}
            else route
            for route in matrix
        )
    if personal_os_enabled:
        matrix += (
            _route("GET", "/personal-os/local/sources", RouteCategory.DOMAIN_READ),
            _route("POST", "/personal-os/local/work", RouteCategory.PROPOSAL),
            _route("GET", "/personal-os/local/work/{work_id}", RouteCategory.DOMAIN_READ),
            _route("POST", "/personal-os/local/work/{work_id}/result", RouteCategory.PROPOSAL),
            _route(
                "POST",
                "/secretary/personal-os/work-results",
                RouteCategory.PROPOSAL,
                tailnet_work_secretary=True,
            ),
        )
    if data_deletion_enabled:
        matrix += (
            _route("GET", "/data-deletion", RouteCategory.DOMAIN_READ, tailnet_work_shared=True),
            _route(
                "GET", "/data-deletion/history", RouteCategory.DOMAIN_READ, tailnet_work_shared=True
            ),
            _route("POST", "/data-deletion", RouteCategory.PROPOSAL, tailnet_work_shared=True),
        )
    identities = {(route.method, route.path_template) for route in matrix}
    if len(identities) != len(matrix):
        raise ValueError("access_profile_route_duplicate")
    return matrix


def _matches_path(path_template: str, request_path: str) -> bool:
    template_parts = path_template.split("/")
    request_parts = request_path.split("/")
    if len(template_parts) != len(request_parts):
        return False
    return all(
        bool(request_part)
        if template_part.startswith("{") and template_part.endswith("}")
        else template_part == request_part
        for template_part, request_part in zip(template_parts, request_parts, strict=True)
    )


def route_contract_for(
    matrix: tuple[RouteContract, ...],
    *,
    method: str,
    path: str,
) -> RouteContract | None:
    normalized_method = method.upper()
    return next(
        (
            route
            for route in matrix
            if route.method == normalized_method and _matches_path(route.path_template, path)
        ),
        None,
    )


@dataclass(frozen=True, slots=True)
class AccessDecision:
    allowed: bool
    error_code: str | None
    route: RouteContract | None


def _route_allowed(profile: AccessProfile, route: RouteContract) -> bool:
    return (
        profile is AccessProfile.LOCAL_FULL
        or (profile is AccessProfile.TAILNET_READ_ONLY and route.tailnet_read_only)
        or (
            profile is AccessProfile.TAILNET_TODO_WRITE
            and (route.tailnet_read_only or route.tailnet_todo_write)
        )
        or (
            profile is AccessProfile.TAILNET_WORK_WRITE
            and (
                route.tailnet_read_only
                or route.tailnet_work_shared
                or route.tailnet_work_project_write
                or route.tailnet_work_calendar_write
                or route.tailnet_work_activity_read
                or route.tailnet_work_activity_write
                or route.tailnet_work_todo_write
                or route.tailnet_work_briefing_read
                or route.tailnet_work_scheduled_read
                or route.tailnet_work_inbox_read
                or route.tailnet_work_inbox_capture
                or route.tailnet_work_notes_read
                or route.tailnet_work_local_ai_status_read
                or route.tailnet_work_secretary
                or route.tailnet_work_research_read
            )
        )
    )


def decide_access(
    profile: AccessProfile,
    matrix: tuple[RouteContract, ...],
    *,
    method: str,
    path: str,
) -> AccessDecision:
    route = route_contract_for(matrix, method=method, path=path)
    allowed = route is not None and _route_allowed(profile, route)
    return AccessDecision(
        allowed=allowed,
        error_code=None if allowed else ACCESS_PROFILE_DENIED,
        route=route,
    )


def capability_projection(
    profile: AccessProfile,
    matrix: tuple[RouteContract, ...],
    *,
    chat_available: bool = True,
    personal_os_available: bool = False,
    timezone_name: str = "Asia/Ho_Chi_Minh",
) -> dict[str, object]:
    allowed = tuple(
        route
        for route in matrix
        if not route.path_template.startswith("/static/") and _route_allowed(profile, route)
    )
    remote_capabilities = {
        "todo_create": profile
        in {
            AccessProfile.TAILNET_TODO_WRITE,
            AccessProfile.TAILNET_WORK_WRITE,
        },
        "todo_edit": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_todo_write for route in allowed),
        "todo_complete": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_todo_write for route in allowed),
        "todo_archive": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_todo_write for route in allowed),
        "todo_restore": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_todo_write for route in allowed),
        "projects": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_project_write for route in allowed),
        "calendar_local": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_calendar_write for route in allowed),
        "inbox_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_read for route in allowed),
        "inbox_capture": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_capture for route in allowed),
        "inbox_triage": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_capture for route in allowed),
        "inbox_to_todo": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_capture for route in allowed),
        "inbox_to_note": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_capture for route in allowed),
        "inbox_to_project": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_inbox_capture for route in allowed),
        "notes_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_notes_read for route in allowed),
        "knowledge_save": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.path_template.endswith("/knowledge-proposal") for route in allowed),
        "notes_metadata_review": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.path_template == "/notes/actions" for route in allowed),
        "activity_write": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_activity_write for route in allowed),
        "morning_briefing_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_briefing_read for route in allowed),
        "scheduled_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_scheduled_read for route in allowed),
        "local_ai_status_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_local_ai_status_read for route in allowed),
        "research_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(route.tailnet_work_research_read for route in allowed),
        "secretary_read": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(
            route.tailnet_work_secretary and route.category is RouteCategory.DOMAIN_READ
            for route in allowed
        ),
        "secretary_proposal": profile is AccessProfile.TAILNET_WORK_WRITE
        and any(
            route.tailnet_work_secretary and route.category is RouteCategory.PROPOSAL
            for route in allowed
        ),
        "context_exchange": profile is AccessProfile.TAILNET_WORK_WRITE
        and all(
            any(route.path_template == path for route in allowed)
            for path in (
                "/secretary/context-packages/preview",
                "/secretary/context-packages/consume",
            )
        ),
    }
    return {
        "runtime_capabilities": {
            "chat": chat_available and any(route.path_template == "/chat" for route in allowed),
            "personal_os_local": personal_os_available and profile is AccessProfile.LOCAL_FULL,
            "timezone": timezone_name,
        },
        "schema_version": "access_capabilities.v1",
        "profile": profile.value,
        "read_only": profile is AccessProfile.TAILNET_READ_ONLY,
        "persistent_approval_allowed": profile is AccessProfile.LOCAL_FULL,
        "remote_write_domain": (
            "todo_create" if profile is AccessProfile.TAILNET_TODO_WRITE else None
        ),
        "remote_write_capabilities": remote_capabilities,
        "allowed_api_requests": [
            {"method": route.method, "path": route.path_template}
            for route in allowed
            if chat_available or route.path_template != "/chat"
        ],
    }


__all__ = [
    "ACCESS_PROFILE_DENIED",
    "REMOTE_ALWAYS_ALLOW_DENIED",
    "APPLICATION_ROUTE_MATRIX",
    "AccessDecision",
    "AccessProfile",
    "DomainMutationInventory",
    "RouteCategory",
    "RouteContract",
    "TAILNET_API_KEY_LENGTH",
    "WORK_WRITE_DOMAIN_INVENTORY",
    "build_route_matrix",
    "activity_action_allowed",
    "calendar_action_allowed",
    "capability_projection",
    "decide_access",
    "is_tailnet_api_key",
    "inbox_action_allowed",
    "todo_action_allowed",
    "route_contract_for",
    "static_asset_route_matrix",
]
