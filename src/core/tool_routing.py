"""Deterministic, policy-subordinate routing for model-visible tool schemas.

Routing never grants execution permission. It only narrows a list of tools that
has already passed the session/data-boundary filter in ``Agent``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace

from src.core.file_request import (
    is_direct_read_request,
    negates_direct_read_request,
)


@dataclass(frozen=True)
class ToolRoute:
    """A tunable intent group.

    ``triggers`` are normalized phrases, not regexes. ``tool_names`` is the
    complete workflow plan; non-empty ``entry_tool_names`` advertises only its
    first safe phase. Keeping the rules as data makes additions reviewable and
    avoids scattering keyword checks through the agent loop.
    """

    name: str
    tool_names: tuple[str, ...]
    triggers: tuple[str, ...]
    entry_tool_names: tuple[str, ...] = ()
    model_instruction: str = ""
    requires_tool_call: bool = False


@dataclass(frozen=True)
class ToolOutcome:
    """Trusted execution metadata from the current model/tool cycle."""

    tool_name: str
    success: bool


@dataclass(frozen=True)
class AmbiguityRule:
    """A high-signal phrase that needs user clarification before tool use."""

    name: str
    triggers: tuple[str, ...]


@dataclass(frozen=True)
class RoutePrecedenceRule:
    """Resolve overlapping noun routes using an explicit leading action."""

    name: str
    preferred_route_name: str
    suppressed_route_names: tuple[str, ...]
    leading_triggers: tuple[str, ...]
    context_triggers: tuple[str, ...]
    max_prefix_words: int = 4


@dataclass(frozen=True)
class ToolTransition:
    """Tools advertised after a known tool outcome.

    An empty ``next_tool_names`` tuple deliberately means that the next model
    turn receives no tools and must summarize the result.
    """

    name: str
    after_tool: str
    success: bool
    next_tool_names: tuple[str, ...]
    required_planned_tool_names: tuple[str, ...] = ()
    completed_tool_names: tuple[str, ...] = ()
    include_remaining_planned: bool = False
    model_instruction: str = ""
    requires_tool_call: bool = False


@dataclass(frozen=True)
class RoutingDecision:
    """Current advertised subset plus the immutable plan for this user turn."""

    tool_names: tuple[str, ...]
    source: str
    matched_routes: tuple[str, ...] = ()
    planned_tool_names: tuple[str, ...] = ()
    model_instruction: str = ""
    requires_tool_call: bool = False


# This is the single tuning surface for natural-language routing. Prefer narrow,
# high-signal phrases; an unmatched request safely falls back to all tools that
# already passed the session policy filter.
DEFAULT_TOOL_ROUTES: tuple[ToolRoute, ...] = (
    ToolRoute(
        name="file_search_read",
        tool_names=("search_local_files", "read_file"),
        entry_tool_names=("search_local_files",),
        triggers=(
            "tìm rồi đọc",
            "tìm và đọc",
            "tìm file rồi đọc",
            "định vị file rồi đọc",
            "tìm trong file rồi đọc",
            "tìm trong tệp rồi đọc",
            "search rồi read",
            "search then read",
            "read file args",
            "không đoán path rồi đọc",
        ),
        model_instruction=(
            "Yêu cầu này cần tìm rồi đọc file. Hãy gọi search_local_files trước, "
            "sau đó dùng nguyên read_file_args để gọi read_file; không trả lời từ "
            "match_text/excerpt. Để tìm mọi root, bỏ trống path/root_index hoặc "
            "dùng path='' và root_index=0."
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="file_search",
        tool_names=("search_local_files",),
        triggers=(
            "tìm trong file",
            "tìm trong tệp",
            "tìm trong thư mục",
            "tìm file",
            "định vị file",
            "search repository",
            "search in folder",
            "tìm trong mã nguồn",
            "search source code",
            "chưa biết file",
            "chưa biết path",
            "không đoán path",
            "tìm file chính xác",
            "mọi allowed root",
            "toàn bộ allowed roots",
            "trên mọi root",
        ),
        model_instruction=(
            "Yêu cầu này chỉ cần định vị/search file. Hãy gọi search_local_files; "
            "không tự mở kết quả nếu workflow gốc không yêu cầu đọc nội dung."
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="file_direct_read",
        tool_names=("read_file",),
        triggers=(
            "đọc file",
            "đọc tệp",
            "mở file",
            "đọc path",
            "path tương đối",
        ),
        model_instruction=(
            "Đường dẫn đã được cung cấp; chỉ dùng read_file, không thay bằng search."
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_add",
        tool_names=("add_todo",),
        triggers=(
            "thêm todo",
            "tạo todo",
            "thêm việc cần làm",
            "tạo việc cần làm",
            "add todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_list",
        tool_names=("list_todos",),
        triggers=(
            "xem todo",
            "liệt kê todo",
            "liệt kê các việc cần làm",
            "liệt kê việc cần làm",
            "danh sách todo",
            "danh sách việc",
            "xem việc cần làm",
            "list todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_complete",
        tool_names=("complete_todo",),
        triggers=(
            "hoàn thành việc",
            "hoàn thành todo",
            "đánh dấu hoàn thành",
            "complete todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_archive",
        tool_names=("archive_todo",),
        triggers=(
            "archive todo",
            "archive việc",
            "lưu trữ todo",
            "lưu trữ việc đã hoàn thành",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_restore_archived",
        tool_names=("restore_archived_todo",),
        triggers=(
            "khôi phục todo đã archive",
            "đưa todo khỏi archive",
            "restore archived todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_delete_completed",
        tool_names=("delete_completed_todo",),
        triggers=(
            "xóa todo hoàn thành",
            "xóa todo đã hoàn thành",
            "xóa việc đã hoàn thành",
            "delete completed todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_delete",
        tool_names=("delete_todo",),
        triggers=(
            "delete_todo",
            "delete todo",
            "xóa todo",
            "xóa việc",
            "xóa vĩnh viễn todo",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_set_reminder",
        tool_names=("set_todo_reminder",),
        triggers=(
            "đặt nhắc cho todo",
            "đặt giờ nhắc todo",
            "set todo reminder",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="todo_clear_reminder",
        tool_names=("clear_todo_reminder",),
        triggers=(
            "gỡ nhắc cho todo",
            "xóa giờ nhắc todo",
            "clear todo reminder",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="memory_save",
        tool_names=("save_memory",),
        triggers=(
            "hãy ghi nhớ",
            "ghi nhớ rằng",
            "nhớ rằng",
            "lưu vào bộ nhớ",
            "save memory",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="memory_search",
        tool_names=("search_memory",),
        triggers=(
            "tìm trong bộ nhớ",
            "tìm ký ức",
            "search memory",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="memory_delete",
        tool_names=("delete_memory",),
        triggers=(
            "delete_memory",
            "delete memory",
            "xóa ký ức",
            "xóa bộ nhớ",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="profile_update",
        tool_names=("update_profile",),
        triggers=(
            "cập nhật hồ sơ",
            "cập nhật profile",
            "update profile",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="web_research_save",
        tool_names=("web_search", "save_research_note"),
        entry_tool_names=("web_search",),
        triggers=(
            "tìm trên web rồi lưu vào obsidian",
            "tìm trên mạng rồi lưu vào obsidian",
            "research web rồi lưu vào obsidian",
            "research and save to obsidian",
            "search web and save to obsidian",
        ),
        model_instruction=(
            "Đây là workflow research rồi lưu. Hãy gọi web_search trước. "
            "Chỉ sau khi search thành công mới tổng hợp đúng dữ liệu công khai "
            "đã nhận và gọi save_research_note; execution layer sẽ xin approval "
            "riêng cho từng side effect."
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="research_note_save",
        tool_names=("save_research_note",),
        triggers=(
            "lưu nghiên cứu",
            "lưu kết quả nghiên cứu",
            "lưu vào obsidian",
            "lưu sang obsidian",
            "ghi vào obsidian",
            "save research note",
            "save research to obsidian",
            "save to obsidian",
        ),
        model_instruction=(
            "Chỉ lưu dữ liệu đã là PUBLIC trong phiên này. Hãy tạo đúng một "
            "save_research_note; không đọc, search hoặc ghi đè vault."
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="note_create",
        tool_names=("create_note",),
        triggers=(
            "tạo ghi chú",
            "thêm ghi chú",
            "lưu thành ghi chú",
            "thành ghi chú",
            "create note",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="note_search",
        tool_names=("search_notes",),
        triggers=(
            "tìm ghi chú",
            "tìm trong ghi chú",
            "search notes",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="note_get",
        tool_names=("get_note",),
        triggers=(
            "mở ghi chú",
            "đọc ghi chú",
            "xem ghi chú",
            "get note",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="note_delete",
        tool_names=("delete_note",),
        triggers=(
            "delete_note",
            "delete note",
            "xóa ghi chú",
            "xóa ý tưởng",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="calendar_create",
        tool_names=("create_calendar_event",),
        triggers=(
            "tạo sự kiện",
            "thêm sự kiện",
            "lên lịch cuộc họp",
            "đặt lịch cuộc họp",
            "create calendar event",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="calendar_list",
        tool_names=("list_calendar_events",),
        triggers=(
            "xem lịch",
            "xem sự kiện",
            "danh sách sự kiện",
            "list calendar events",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="calendar_delete",
        tool_names=("delete_calendar_event",),
        triggers=(
            "delete_calendar_event",
            "delete calendar event",
            "xóa sự kiện",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="scheduler_create",
        tool_names=("schedule_task",),
        triggers=(
            "lên lịch chạy",
            "nhắc tôi lúc",
            "hẹn giờ",
            "schedule task",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="scheduler_list",
        tool_names=("list_scheduled_tasks",),
        triggers=(
            "task đã lên lịch",
            "danh sách task đã lên lịch",
            "list scheduled tasks",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="scheduler_cancel",
        tool_names=("cancel_scheduled_task",),
        triggers=(
            "hủy task đã lên lịch",
            "hủy lịch chạy",
            "cancel scheduled task",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="scheduler_delete",
        tool_names=("delete_scheduled_task",),
        triggers=(
            "delete_scheduled_task",
            "delete scheduled task",
            "xóa task đã lên lịch",
            "xóa tác vụ hẹn giờ",
        ),
        requires_tool_call=True,
    ),
    ToolRoute(
        name="time",
        tool_names=("get_time",),
        triggers=(
            "mấy giờ",
            "ngày giờ",
            "giờ hiện tại",
            "current time",
            "timezone",
            "múi giờ",
        ),
    ),
    ToolRoute(
        name="web",
        tool_names=("web_search",),
        triggers=(
            "web search",
            "research web",
            "tìm trên web",
            "tìm trên mạng",
            "tra cứu online",
            "tìm trên internet",
        ),
    ),
    ToolRoute(
        name="echo",
        tool_names=("echo",),
        triggers=("echo", "lặp lại nguyên văn"),
    ),
)


# These rules are evaluated only when no explicit tool identifier or clear
# intent route matched. A qualifier such as "ghi chú", "cuộc họp" or
# "nhắc tôi lúc" therefore resolves the corresponding ambiguous phrase.
DEFAULT_AMBIGUITY_RULES: tuple[AmbiguityRule, ...] = (
    AmbiguityRule(
        name="save_target",
        triggers=("lưu cái này", "lưu nội dung này", "save this"),
    ),
    AmbiguityRule(
        name="reminder_kind",
        triggers=("nhắc tôi", "đặt lời nhắc", "set a reminder"),
    ),
    AmbiguityRule(
        name="schedule_kind",
        triggers=("lên lịch", "schedule this"),
    ),
    AmbiguityRule(
        name="todo_action",
        triggers=("todo", "to do", "việc cần làm"),
    ),
    AmbiguityRule(
        name="memory_action",
        triggers=(
            "bộ nhớ",
            "ghi nhớ",
            "hồ sơ của tôi",
            "hồ sơ cá nhân",
            "profile",
        ),
    ),
    AmbiguityRule(
        name="note_action",
        triggers=("ghi chú", "note", "notes"),
    ),
    AmbiguityRule(
        name="calendar_action",
        triggers=("calendar", "lịch sự kiện", "cuộc họp", "meeting"),
    ),
    AmbiguityRule(
        name="scheduler_action",
        triggers=("scheduler", "scheduled task"),
    ),
)


DEFAULT_ROUTE_PRECEDENCE_RULES: tuple[RoutePrecedenceRule, ...] = (
    RoutePrecedenceRule(
        name="todo_delete_completed_specific",
        preferred_route_name="todo_delete_completed",
        suppressed_route_names=("todo_delete",),
        leading_triggers=("xóa", "delete"),
        context_triggers=(
            "todo hoàn thành",
            "todo đã hoàn thành",
            "việc đã hoàn thành",
            "completed todo",
        ),
    ),
    RoutePrecedenceRule(
        name="todo_add_action",
        preferred_route_name="todo_add",
        suppressed_route_names=("todo_list",),
        leading_triggers=("thêm", "tạo", "add", "create"),
        context_triggers=("todo", "việc cần làm", "danh sách việc"),
    ),
)


# Ordered by safety/workflow priority. A successful read is terminal even if a
# model requested multiple file tools in the same batch.
DEFAULT_TOOL_TRANSITIONS: tuple[ToolTransition, ...] = (
    ToolTransition(
        name="read_complete",
        after_tool="read_file",
        success=True,
        next_tool_names=(),
        completed_tool_names=("search_local_files", "read_file"),
        include_remaining_planned=True,
        model_instruction=(
            "Bước đọc đã hoàn tất. Không gọi lại tool file; trả lời từ dữ liệu read_file "
            "hoặc tiếp tục đúng phần việc còn lại đã được quảng bá."
        ),
        requires_tool_call=True,
    ),
    ToolTransition(
        name="search_then_read",
        after_tool="search_local_files",
        success=True,
        next_tool_names=("read_file",),
        required_planned_tool_names=("read_file",),
        completed_tool_names=("search_local_files",),
        model_instruction=(
            "Search đã hoàn tất. Bắt buộc gọi read_file bằng nguyên read_file_args "
            "trong JSON result; không trả lời từ match_text/excerpt."
        ),
        requires_tool_call=True,
    ),
    ToolTransition(
        name="search_complete",
        after_tool="search_local_files",
        success=True,
        next_tool_names=(),
        completed_tool_names=("search_local_files",),
        include_remaining_planned=True,
        model_instruction=(
            "Search đã hoàn tất và workflow gốc không yêu cầu đọc file. "
            "Không tự mở kết quả; hãy trả lời từ metadata search hoặc tiếp tục "
            "đúng phần việc còn lại đã được quảng bá."
        ),
        requires_tool_call=True,
    ),
    ToolTransition(
        name="web_research_then_save",
        after_tool="web_search",
        success=True,
        next_tool_names=("save_research_note",),
        required_planned_tool_names=("save_research_note",),
        completed_tool_names=("web_search",),
        model_instruction=(
            "Web search đã hoàn tất. Tổng hợp chỉ từ dữ liệu công khai vừa nhận, "
            "giữ URL nguồn, rồi bắt buộc gọi save_research_note đúng một lần. "
            "Không đọc bất kỳ dữ liệu local nào."
        ),
        requires_tool_call=True,
    ),
    ToolTransition(
        name="retry_read",
        after_tool="read_file",
        success=False,
        next_tool_names=("read_file",),
        model_instruction=(
            "read_file vừa lỗi. Nếu retry, bắt buộc gọi lại read_file với đúng arguments "
            "của lần trước; không tự sửa path hoặc root_index."
        ),
        requires_tool_call=True,
    ),
    ToolTransition(
        name="retry_search",
        after_tool="search_local_files",
        success=False,
        next_tool_names=("search_local_files",),
        model_instruction=(
            "search_local_files vừa lỗi. Chỉ retry bằng search_local_files với arguments "
            "đã sửa theo error; không chuyển sang tool khác."
        ),
        requires_tool_call=True,
    ),
)


_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize_routing_text(value: str) -> str:
    """Normalize Vietnamese/English text for literal phrase matching."""

    decomposed = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    without_marks = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return " ".join(part for part in _NON_WORD.split(without_marks) if part)


def _contains_phrase(normalized_text: str, phrase: str) -> bool:
    normalized_phrase = normalize_routing_text(phrase)
    if not normalized_phrase:
        return False
    return f" {normalized_phrase} " in f" {normalized_text} "


def _has_early_phrase(
    normalized_text: str,
    phrase: str,
    *,
    max_prefix_words: int,
) -> bool:
    words = normalized_text.split()
    phrase_words = normalize_routing_text(phrase).split()
    if not phrase_words or max_prefix_words < 0:
        return False
    max_start = min(max_prefix_words, len(words) - len(phrase_words))
    negative_prefix_words = {"khong", "dung", "not", "never"}
    for start in range(max_start + 1):
        if words[start : start + len(phrase_words)] != phrase_words:
            continue
        return not negative_prefix_words.intersection(words[:start])
    return False


def _mentions_tool_identifier(user_input: str, tool_name: str) -> bool:
    """Match exact runtime identifiers such as ``search_local_files``."""

    pattern = rf"(?<![A-Za-z0-9_]){re.escape(tool_name)}(?![A-Za-z0-9_])"
    return re.search(pattern, user_input, flags=re.IGNORECASE) is not None


def _negates_tool_identifier(user_input: str, tool_name: str) -> bool:
    pattern = (
        r"(?:"
        r"(?:không|khong)"
        r"(?:\s+(?:được(?:\s+phép)?|duoc(?:\s+phep)?|"
        r"cần(?:\s+phải)?|can(?:\s+phai)?|nên|nen))?"
        r"|đừng|do\s+not|don't|never"
        r")\s+"
        r"(?:(?:dùng|gọi|sử\s+dụng|use|call)\s+)"
        rf"`?{re.escape(tool_name)}`?"
    )
    return re.search(pattern, user_input, flags=re.IGNORECASE) is not None


def _is_tool_meta_request(
    normalized_input: str,
    tool_names: Sequence[str],
) -> bool:
    if not tool_names:
        return False
    meta_phrases = (
        "giai thich",
        "so sanh",
        "khac nhau",
        "lam gi",
        "what does",
        "difference between",
        "explain",
    )
    return any(phrase in normalized_input for phrase in meta_phrases)


def without_completed_tools(
    decision: RoutingDecision,
    completed_tool_names: Sequence[str],
) -> RoutingDecision:
    """Remove successful tools from the current step and remaining plan."""

    completed = frozenset(completed_tool_names)
    if not completed:
        return decision
    tool_names = tuple(name for name in decision.tool_names if name not in completed)
    return replace(
        decision,
        tool_names=tool_names,
        planned_tool_names=tuple(
            name for name in decision.planned_tool_names if name not in completed
        ),
        requires_tool_call=(decision.requires_tool_call and bool(tool_names)),
    )


class ToolRouter:
    """Pure, stateless router suitable for unit testing and safe reuse."""

    def __init__(
        self,
        routes: Sequence[ToolRoute] = DEFAULT_TOOL_ROUTES,
        ambiguity_rules: Sequence[AmbiguityRule] = DEFAULT_AMBIGUITY_RULES,
        transitions: Sequence[ToolTransition] = DEFAULT_TOOL_TRANSITIONS,
        precedence_rules: Sequence[RoutePrecedenceRule] = DEFAULT_ROUTE_PRECEDENCE_RULES,
    ) -> None:
        self._routes = tuple(routes)
        self._ambiguity_rules = tuple(ambiguity_rules)
        self._transitions = tuple(transitions)
        self._precedence_rules = tuple(precedence_rules)

    @property
    def routes(self) -> tuple[ToolRoute, ...]:
        return self._routes

    @property
    def transitions(self) -> tuple[ToolTransition, ...]:
        return self._transitions

    @property
    def ambiguity_rules(self) -> tuple[AmbiguityRule, ...]:
        return self._ambiguity_rules

    @property
    def precedence_rules(self) -> tuple[RoutePrecedenceRule, ...]:
        return self._precedence_rules

    def select(
        self,
        user_input: str,
        eligible_tool_names: Sequence[str],
        *,
        outcomes: Sequence[ToolOutcome] = (),
    ) -> RoutingDecision:
        """Return an ordered subset of already-eligible tools.

        Exact tool identifiers take precedence over intent phrases. If no rule
        matches, all eligible tools remain visible for backward compatibility.
        A rule that matches only ineligible/unregistered tools returns an empty
        set instead of widening back to the fallback.
        """

        eligible = tuple(dict.fromkeys(eligible_tool_names))
        normalized_input = normalize_routing_text(user_input)
        known_tool_names = tuple(
            dict.fromkeys(
                (
                    *eligible,
                    *(tool_name for route in self._routes for tool_name in route.tool_names),
                )
            )
        )
        negated_identifiers = frozenset(
            name for name in known_tool_names if _negates_tool_identifier(user_input, name)
        )
        negated_direct_read = negates_direct_read_request(user_input)
        forbidden_tool_names = set(negated_identifiers)
        if negated_direct_read:
            forbidden_tool_names.add("read_file")
        selectable = tuple(name for name in eligible if name not in forbidden_tool_names)
        matching_routes = tuple(
            route
            for route in self._routes
            if any(_contains_phrase(normalized_input, trigger) for trigger in route.triggers)
            and not forbidden_tool_names.intersection(route.tool_names)
        )
        for precedence_rule in self._precedence_rules:
            if not any(
                _has_early_phrase(
                    normalized_input,
                    trigger,
                    max_prefix_words=precedence_rule.max_prefix_words,
                )
                for trigger in precedence_rule.leading_triggers
            ) or not any(
                _contains_phrase(normalized_input, trigger)
                for trigger in precedence_rule.context_triggers
            ):
                continue
            preferred_route = next(
                (
                    route
                    for route in self._routes
                    if route.name == precedence_rule.preferred_route_name
                ),
                None,
            )
            matching_routes = tuple(
                route
                for route in matching_routes
                if route.name not in precedence_rule.suppressed_route_names
            )
            if (
                preferred_route is not None
                and not forbidden_tool_names.intersection(preferred_route.tool_names)
                and preferred_route not in matching_routes
            ):
                matching_routes = (*matching_routes, preferred_route)
        if (
            not negated_direct_read
            and is_direct_read_request(user_input)
            and not any(route.name == "file_direct_read" for route in matching_routes)
        ):
            direct_route = next(
                (route for route in self._routes if route.name == "file_direct_read"),
                None,
            )
            if direct_route is not None:
                matching_routes = (*matching_routes, direct_route)
        matching_route_names = {route.name for route in matching_routes}
        ambiguous_file_clauses = False
        if {
            "file_search",
            "file_direct_read",
        } <= matching_route_names and "file_search_read" not in matching_route_names:
            has_sequence = any(
                phrase in normalized_input for phrase in ("roi doc", "sau do doc", "then read")
            )
            if has_sequence:
                search_read_route = next(
                    (route for route in self._routes if route.name == "file_search_read"),
                    None,
                )
                if search_read_route is not None:
                    matching_routes = (
                        search_read_route,
                        *(
                            route
                            for route in matching_routes
                            if route.name not in {"file_search", "file_direct_read"}
                        ),
                    )
                    matching_route_names = {route.name for route in matching_routes}
            else:
                ambiguous_file_clauses = True
        if "file_search_read" in matching_route_names:
            matching_routes = tuple(
                route
                for route in matching_routes
                if route.name not in {"file_search", "file_direct_read"}
            )
        elif "file_search" in matching_route_names:
            matching_routes = tuple(
                route for route in matching_routes if route.name != "file_direct_read"
            )

        explicit = {name for name in selectable if _mentions_tool_identifier(user_input, name)}
        if ambiguous_file_clauses:
            base_decision = RoutingDecision(
                tool_names=(),
                source="ambiguity:file_clauses",
                model_instruction=(
                    "Yêu cầu vừa search vừa nêu một file đọc độc lập nhưng chưa rõ "
                    "quan hệ. Không gọi tool; hãy hỏi người dùng muốn đọc kết quả "
                    "search hay đọc path đã nêu."
                ),
            )
        elif _is_tool_meta_request(
            normalized_input,
            tuple(explicit),
        ):
            base_decision = RoutingDecision(
                tool_names=(),
                source="tool_meta",
                model_instruction=(
                    "Người dùng đang hỏi về tool, không yêu cầu thực thi. "
                    "Không gọi tool; hãy giải thích ngắn gọn."
                ),
            )
        elif explicit:
            requires_search_first = "read_file" in explicit and (
                "search_local_files" in explicit
                or any(
                    route.name in {"file_search", "file_search_read"} for route in matching_routes
                )
            )
            planned = set(explicit)
            planned.update(tool_name for route in matching_routes for tool_name in route.tool_names)
            explicit = set(planned)
            matched_routes = tuple(route.name for route in matching_routes)
            instruction = (
                "Người dùng đã chỉ định tool bằng runtime identifier. Hãy gọi đúng "
                "tool được quảng bá thay vì mô tả hoặc xin xác nhận bằng lời; "
                "execution layer sẽ tự xử lý policy/approval."
            )
            if requires_search_first:
                planned.update(("search_local_files", "read_file"))
                explicit = {"search_local_files"}
                matched_routes = (
                    "file_search_read",
                    *(
                        route.name
                        for route in matching_routes
                        if route.name
                        not in {
                            "file_search",
                            "file_search_read",
                            "file_direct_read",
                        }
                    ),
                )
                file_route = next(
                    (route for route in self._routes if route.name == "file_search_read"),
                    None,
                )
                if file_route is not None:
                    instruction = file_route.model_instruction
            selected = tuple(name for name in selectable if name in explicit)
            base_decision = RoutingDecision(
                tool_names=selected,
                source="explicit_tool",
                matched_routes=matched_routes,
                planned_tool_names=tuple(name for name in selectable if name in planned),
                model_instruction=instruction,
                requires_tool_call=(
                    bool(selected) and all(outcome.success for outcome in outcomes)
                ),
            )
        elif matching_routes:
            planned = {tool_name for route in matching_routes for tool_name in route.tool_names}
            entry = {tool_name for route in matching_routes for tool_name in route.entry_tool_names}
            selected_names = entry or planned
            selected = tuple(name for name in selectable if name in selected_names)
            instructions = tuple(
                dict.fromkeys(
                    route.model_instruction for route in matching_routes if route.model_instruction
                )
            )
            base_decision = RoutingDecision(
                tool_names=selected,
                source="intent",
                matched_routes=tuple(route.name for route in matching_routes),
                planned_tool_names=tuple(name for name in selectable if name in planned),
                model_instruction="\n".join(instructions),
                requires_tool_call=(
                    bool(selected)
                    and all(outcome.success for outcome in outcomes)
                    and any(route.requires_tool_call for route in matching_routes)
                ),
            )
        elif forbidden_tool_names:
            base_decision = RoutingDecision(
                tool_names=(),
                source="negation",
                model_instruction=(
                    "Người dùng đã phủ định hành động/tool này. Không gọi tool bị "
                    "phủ định và không thay thế bằng tool khác nếu chưa có yêu cầu "
                    "hành động dương rõ ràng."
                ),
            )
        else:
            matching_ambiguities = tuple(
                rule
                for rule in self._ambiguity_rules
                if any(_contains_phrase(normalized_input, trigger) for trigger in rule.triggers)
            )
            if matching_ambiguities:
                base_decision = RoutingDecision(
                    tool_names=(),
                    source="ambiguity",
                    matched_routes=tuple(rule.name for rule in matching_ambiguities),
                    model_instruction=(
                        "Yêu cầu còn mơ hồ giữa nhiều đích/hành động. Không gọi tool; "
                        "hãy hỏi một câu ngắn để người dùng làm rõ."
                    ),
                )
            else:
                base_decision = RoutingDecision(
                    tool_names=selectable,
                    source="fallback",
                )

        if not outcomes:
            return base_decision

        planned_set = frozenset(base_decision.planned_tool_names)
        for transition in self._transitions:
            if not frozenset(transition.required_planned_tool_names) <= planned_set:
                continue
            if not any(
                outcome.tool_name == transition.after_tool and outcome.success is transition.success
                for outcome in outcomes
            ):
                continue
            next_names = set(transition.next_tool_names)
            if transition.include_remaining_planned:
                next_names.update(planned_set.difference(transition.completed_tool_names))
            selected = tuple(name for name in selectable if name in next_names)
            return RoutingDecision(
                tool_names=selected,
                source=f"transition:{transition.name}",
                matched_routes=base_decision.matched_routes,
                planned_tool_names=base_decision.planned_tool_names,
                model_instruction=transition.model_instruction,
                requires_tool_call=(transition.requires_tool_call and bool(selected)),
            )

        return base_decision
