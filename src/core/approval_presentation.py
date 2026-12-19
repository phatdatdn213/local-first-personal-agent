"""Natural-language presentation for approval requests.

The execution boundary keeps exact tool names, arguments, scopes and policy
metadata.  This module creates a separate, bounded snapshot for people.  UI
surfaces must render only this snapshot and must never derive consent copy from
raw execution fields.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterable, Mapping, Sequence

from src.core.todo_request import FoodRepeatRule, TODO_REPEAT_LABELS, TodoRepeatInterval

_MAX_TITLE_CHARS = 180
_MAX_DESCRIPTION_CHARS = 500
_MAX_FIELD_LABEL_CHARS = 80
_MAX_FIELD_VALUE_CHARS = 1_200
_MAX_FIELDS = 12
_DELEGATION_PREFIX = "delegate_agent_"
_MCP_PREFIX = "mcp_"


@dataclass(frozen=True)
class ApprovalField:
    """One plain-text fact that helps a person inspect an action."""

    label: str
    value: str

    def to_public_dict(self) -> dict[str, str]:
        return {"label": self.label, "value": self.value}


@dataclass(frozen=True)
class ApprovalPresentation:
    """A bounded, non-authoritative description of one pending action."""

    title: str
    description: str
    impact: str
    fields: tuple[ApprovalField, ...] = ()
    can_approve: bool = True
    destructive: bool = False

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "description": self.description,
            "impact": self.impact,
            "fields": [field.to_public_dict() for field in self.fields],
            "can_approve": self.can_approve,
            **({"destructive": True} if self.destructive else {}),
        }


def _plain_text(value: object, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    safe_characters = []
    for character in value:
        category = unicodedata.category(character)
        if category in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            safe_characters.append(" ")
        else:
            safe_characters.append(character)
    rendered = " ".join("".join(safe_characters).split())
    if len(rendered) <= limit:
        return rendered
    return rendered[: max(1, limit - 1)].rstrip() + "…"


def _text(arguments: Mapping[str, Any], name: str, *, limit: int = 500) -> str:
    return _plain_text(arguments.get(name), limit=limit)


def _positive_number(arguments: Mapping[str, Any], name: str) -> str:
    value = arguments.get(name)
    if type(value) is int and value > 0:
        return f"Số {value}"
    return "Mục đã chọn"


def _nonnegative_number(arguments: Mapping[str, Any], name: str) -> str:
    value = arguments.get(name)
    return str(value) if type(value) is int and value >= 0 else "Không xác định"


def _optional_positive_number(arguments: Mapping[str, Any], name: str) -> str:
    value = arguments.get(name)
    if value is None:
        return "Không gắn"
    return f"Số {value}" if type(value) is int and value > 0 else "Không hợp lệ"


def _field(
    label: str, value: object, *, limit: int = _MAX_FIELD_VALUE_CHARS
) -> ApprovalField | None:
    safe_label = _plain_text(label, limit=_MAX_FIELD_LABEL_CHARS)
    if isinstance(value, str):
        safe_value = _plain_text(value, limit=limit)
    elif type(value) in {int, float}:
        safe_value = str(value)
    else:
        safe_value = ""
    if not safe_label or not safe_value:
        return None
    return ApprovalField(safe_label, safe_value)


def _fields(*values: ApprovalField | None) -> tuple[ApprovalField, ...]:
    return tuple(value for value in values if value is not None)[:_MAX_FIELDS]


def _tags(arguments: Mapping[str, Any], name: str = "tags") -> str:
    raw = arguments.get(name)
    if not isinstance(raw, list):
        return ""
    values = [
        _plain_text(value, limit=80)
        for value in raw
        if isinstance(value, str) and _plain_text(value, limit=80)
    ]
    return ", ".join(values[:12])


def _sources(arguments: Mapping[str, Any]) -> str:
    raw = arguments.get("sources")
    if not isinstance(raw, list):
        return ""
    values = [
        _plain_text(value, limit=240)
        for value in raw
        if isinstance(value, str) and _plain_text(value, limit=240)
    ]
    if not values:
        return ""
    visible = values[:5]
    suffix = f" và {len(values) - len(visible)} nguồn khác" if len(values) > len(visible) else ""
    return "; ".join(visible) + suffix


def _format_datetime(value: object) -> str:
    raw = _plain_text(value, limit=120)
    if not raw:
        return ""
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    rendered = parsed.strftime("%d/%m/%Y lúc %H:%M")
    offset = parsed.utcoffset()
    if offset is None:
        return rendered
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"{rendered} (UTC{sign}{hours:02d}:{minutes:02d})"


def _impact_for(risk: str) -> str:
    messages = {
        "local_write": "Nếu bạn cho phép, dữ liệu lưu trên máy này sẽ được thay đổi.",
        "destructive": (
            "Nếu bạn cho phép, dữ liệu nêu trên sẽ bị xóa vĩnh viễn và có thể không khôi phục được."
        ),
        "external": (
            "Nếu bạn cho phép, dữ liệu nêu trên có thể rời khỏi máy hoặc kích "
            "hoạt một tác vụ bên ngoài."
        ),
        "privileged": (
            "Nếu bạn cho phép, một kết nối mở rộng sẽ được dùng với quyền đã giới hạn trên máy này."
        ),
    }
    return messages.get(
        risk,
        "Hệ thống chưa xác định được tác động của hành động này nên không thể đề nghị cho phép.",
    )


def _presentation(
    *,
    title: str,
    description: str,
    risk: str,
    fields: Iterable[ApprovalField | None] = (),
    can_approve: bool = True,
    destructive: bool = False,
) -> ApprovalPresentation:
    safe_title = _plain_text(title, limit=_MAX_TITLE_CHARS)
    safe_description = _plain_text(description, limit=_MAX_DESCRIPTION_CHARS)
    safe_fields = tuple(field for field in fields if field is not None)[:_MAX_FIELDS]
    return ApprovalPresentation(
        title=safe_title or "Hành động chờ xác nhận",
        description=safe_description or "Hãy kiểm tra hành động trước khi quyết định.",
        impact=_impact_for(risk),
        fields=safe_fields,
        can_approve=can_approve,
        destructive=destructive,
    )


def _add_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Thêm việc cần làm",
        description="Lưu một việc mới vào danh sách trên máy.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Mô tả", _text(arguments, "description", limit=800)),
            _field("Thời hạn", _format_datetime(arguments.get("due_at"))),
        ),
    )


def build_daily_todo_presentation(
    *,
    title: str,
    description: str,
    stop: bool,
    interval: TodoRepeatInterval = "daily",
    repeat_on: int | None = None,
) -> ApprovalPresentation:
    anchor = {
        "daily": "Lặp mỗi ngày.",
        "weekly": "Lặp vào cùng thứ của tuần.",
        "monthly": "Lặp vào cùng ngày của tháng. Nếu tháng thiếu ngày đó, dùng ngày cuối tháng.",
    }[interval]
    label = TODO_REPEAT_LABELS[interval]
    if repeat_on is not None and interval == "weekly":
        weekday = "Chủ nhật" if repeat_on == 7 else f"Thứ {repeat_on + 1}"
        label = f"{label} · {weekday}"
    elif repeat_on is not None and interval == "monthly":
        label = f"{label} · ngày {repeat_on}"
    return _presentation(
        title="Dừng lặp công việc" if stop else "Tạo công việc lặp",
        description=(
            "Dừng tạo các lượt mới. Các Todo đã có vẫn được giữ."
            if stop
            else f"Tạo lượt đầu vào ngày khớp lịch kể từ khi duyệt, theo giờ Việt Nam. {anchor} "
            "Việc chưa xong được lưu trữ sau ngày đến hạn. Không có nhắc giờ. "
            "Lịch lặp được lưu trong SQLite trên máy."
        ),
        risk="local_write",
        fields=_fields(
            _field("Công việc", title),
            _field("Mô tả", description),
            _field("Lặp lại", label) if not stop else None,
        ),
    )


def build_food_group_presentation(
    *,
    booking: str,
    previous: str | None,
    next_title: str | None,
    previous_group: str,
    next_group: str,
    previous_step: str,
    next_step: str,
    status: str,
    posting: str,
    payment: str,
    due: str,
    mode: str,
    project: bool,
) -> ApprovalPresentation:
    title, description = {
        "bind": ("Gắn Todo cũ với nhóm Food", "Giữ mã Todo cũ vì booking và mã bước trùng khớp."),
        "create": ("Tạo Todo cho nhóm Food", "Nhóm hiện tại đang làm và chưa có Todo."),
        "advance": ("Chuyển nhóm Food", "Đóng Todo nhóm cũ và tạo Todo nhóm mới trong cùng lần duyệt."),
        "payment_complete": (
            "Hoàn thành Todo nhận thanh toán",
            "Vault đã xác nhận nhận đủ tiền. Trạng thái booking vẫn theo hồ sơ Food.",
        ),
        "complete": (
            "Đóng Todo nhóm Food",
            "Hồ sơ booking đã hoàn tất."
            if status == "Hoàn tất"
            else "Booking đã chuyển nhóm. Nhóm mới đang chờ.",
        ),
    }[mode]
    return _presentation(
        title=title,
        description=description,
        risk="local_write",
        fields=_fields(
            _field("Booking", booking),
            _field("Todo cũ", previous),
            _field("Todo sau duyệt", next_title),
            _field("Nhóm đã duyệt", (previous_group or "Todo cũ chưa có mã nhóm") if previous else ""),
            _field("Nhóm trong vault", next_group),
            _field("Bước trước theo nhật ký", previous_step),
            _field("Bước hiện tại", next_step),
            _field("Trạng thái booking", status),
            _field("Đăng bài", posting),
            _field("Thanh toán", payment),
            _field("Hạn", due or "Chưa có hạn"),
            _field("Mục tiêu", "Food") if project else None,
        ),
    )


def build_food_repeat_presentation(
    *,
    title: str,
    rule: FoodRepeatRule | None,
    period: str,
    updating: bool,
) -> ApprovalPresentation:
    if rule is None:
        return _presentation(
            title="Hoàn thành Todo định kỳ Food",
            description="Vault đã xác nhận hoàn tất đúng kỳ của Todo.",
            risk="local_write",
            fields=_fields(_field("Công việc", title), _field("Kỳ", period)),
        )
    return _presentation(
        title="Cập nhật lịch định kỳ Food" if updating else "Thiết lập lịch định kỳ Food",
        description="Lưu lịch đã duyệt để Trợ lý tự tạo lượt Todo khi đến ngày.",
        risk="local_write",
        fields=_fields(
            _field("Công việc", title),
            _field("Lặp lại", "Ngày 1 hằng tháng" if rule.interval == "monthly" else "Hằng ngày"),
            _field("Giờ nhắc Việt Nam", rule.reminder or "Không đặt giờ"),
            _field("Kỳ công việc", "Tháng trước" if rule.interval == "monthly" else "Ngày hiện tại"),
        ),
    )


def build_workspace_todo_presentation(
    *,
    title: str,
    due_at: str | None,
    previous: Mapping[str, Any] | None,
    review_day: str | None = None,
    complete: bool = False,
) -> ApprovalPresentation:
    if review_day:
        return _presentation(
            title="Hoàn thành Todo chấm phiên AI CRM" if complete else "Tạo Todo chấm phiên AI CRM",
            description=(
                "Đã xác minh báo cáo chính thức của đúng ngày phiên trong Personal OS."
                if complete
                else "Phiên cần chấm theo lịch làm việc trong Personal OS."
            ),
            risk="local_write",
            fields=_fields(
                _field("Việc cần làm", str(previous["id"])) if previous else None,
                _field("Tiêu đề", title),
                _field("Ngày phiên", review_day),
                _field("Ngày chấm theo lịch", due_at[:10]) if due_at and not complete else None,
            ),
        )
    return _presentation(
        title="Cập nhật Todo từ Work Knowledge" if previous else "Tạo Todo từ Work Knowledge",
        description="Lưu vào Công việc trên máy để Hành trình đọc theo ngày.",
        risk="local_write",
        fields=_fields(
            _field("Tiêu đề cũ", _text(previous, "title", limit=300)) if previous else None,
            _field("Tiêu đề", title),
            _field("Hạn cũ", _format_datetime(previous.get("due_at")) or "Không đặt hạn")
            if previous
            else None,
            _field("Hạn", _format_datetime(due_at) or "Không đặt hạn"),
        ),
    )


def build_workspace_reminder_presentation(
    *, title: str, origin: str, day: str, remind_at: str, previous: str | None, reschedule: bool
) -> ApprovalPresentation:
    return _presentation(
        title="Dời lịch nhắc từ vault" if reschedule else "Tạo lịch nhắc từ vault",
        description="Lưu giờ nhắc vào Công việc trên máy. Dashboard cần mở để báo đúng giờ.",
        risk="local_write",
        fields=_fields(
            _field("Công việc", title),
            _field("Ghi chú nguồn", origin),
            _field("Mốc trong vault", day),
            _field("Giờ nhắc cũ", _format_datetime(previous)) if previous else None,
            _field("Giờ nhắc mới", _format_datetime(remind_at)),
        ),
    )


def build_data_deletion_presentation(
    group: str,
    count: int,
    item: str | None,
    *,
    receipt_id: str,
    milestones: int,
    relations: int,
    conversions: int,
) -> ApprovalPresentation:
    return _presentation(
        title=f"Xóa vĩnh viễn {'cả nhóm' if item is None else 'một mục'} · {group}",
        description="Tạo và xác minh bản sao lưu mã hóa trước khi xóa. Tệp Obsidian được giữ nguyên.",
        risk="destructive",
        destructive=True,
        fields=_fields(
            _field("Nhóm", group),
            _field("Số mục", count),
            _field("Mục đã chọn", item),
            _field("Mã tra cứu", receipt_id),
            _field("Cột mốc sẽ xóa", milestones) if milestones else None,
            _field("Liên kết sẽ gỡ", relations) if relations else None,
            _field("Bản ghi chuyển đổi sẽ xóa", conversions) if conversions else None,
        ),
    )


def _update_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Sửa việc cần làm",
        description="Thay nội dung của đúng Todo đang hoạt động trên máy.",
        risk=risk,
        fields=_fields(
            _field("Việc cần làm", _positive_number(arguments, "todo_id")),
            _field("Tiêu đề mới", _text(arguments, "title", limit=300)),
            _field("Mô tả mới", _text(arguments, "description", limit=800)),
            _field("Thời hạn mới", _format_datetime(arguments.get("due_at"))),
        ),
    )


def _todo_by_id(
    arguments: Mapping[str, Any],
    risk: str,
    *,
    title: str,
    description: str,
) -> ApprovalPresentation:
    return _presentation(
        title=title,
        description=description,
        risk=risk,
        fields=_fields(_field("Việc cần làm", _positive_number(arguments, "todo_id"))),
    )


def _complete_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Đánh dấu việc là đã hoàn thành",
        description="Chuyển việc đã chọn sang danh sách hoàn thành.",
    )


def _archive_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Lưu trữ việc đã hoàn thành",
        description="Ẩn việc đã chọn khỏi danh sách hoàn thành nhưng vẫn giữ lại trên máy.",
    )


def _restore_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Khôi phục việc đã lưu trữ",
        description="Đưa việc đã chọn trở lại danh sách hoàn thành.",
    )


def _delete_completed_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Xóa việc đã hoàn thành",
        description="Xóa vĩnh viễn việc đã chọn khỏi dữ liệu trên máy.",
    )


def _delete_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Xóa việc cần làm",
        description="Xóa vĩnh viễn việc đã chọn, bất kể trạng thái hiện tại.",
    )


def _set_todo_reminder(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Đặt giờ nhắc cho việc cần làm",
        description="Lưu hoặc thay đổi giờ nhắc trên máy cho việc đã chọn.",
        risk=risk,
        fields=_fields(
            _field("Việc cần làm", _positive_number(arguments, "todo_id")),
            _field("Giờ nhắc", _format_datetime(arguments.get("remind_at"))),
        ),
    )


def _clear_todo_reminder(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _todo_by_id(
        arguments,
        risk,
        title="Gỡ giờ nhắc",
        description="Xóa giờ nhắc đang lưu của việc đã chọn.",
    )


def _create_note(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Tạo ghi chú",
        description="Tạo một ghi chú mới trong kho ghi chú trên máy.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Nội dung sẽ lưu", _text(arguments, "content", limit=1_000)),
            _field("Thẻ", _tags(arguments)),
        ),
    )


def _delete_note(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Xóa ghi chú",
        description="Xóa vĩnh viễn ghi chú đã chọn và tệp do trợ lý quản lý.",
        risk=risk,
        fields=_fields(_field("Ghi chú", _positive_number(arguments, "note_id"))),
    )


def _save_memory(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    categories = {
        "general": "Chung",
        "preference": "Sở thích",
        "work": "Công việc",
        "personal": "Cá nhân",
    }
    raw_category = _text(arguments, "category", limit=80) or "general"
    return _presentation(
        title="Lưu vào bộ nhớ dài hạn",
        description="Giữ thông tin này trên máy để trợ lý có thể nhớ trong các lần sau.",
        risk=risk,
        fields=_fields(
            _field("Nội dung sẽ nhớ", _text(arguments, "content", limit=1_000)),
            _field("Nhóm", categories.get(raw_category, raw_category)),
        ),
    )


def _delete_memory(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Xóa khỏi bộ nhớ dài hạn",
        description="Xóa vĩnh viễn thông tin đã chọn khỏi bộ nhớ của trợ lý.",
        risk=risk,
        fields=_fields(_field("Mục ghi nhớ", _positive_number(arguments, "memory_id"))),
    )


def _create_calendar_event(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    sync_google = arguments.get("sync_google") is True
    destination = "Lịch trên máy và Google Calendar" if sync_google else "Lịch trên máy"
    return _presentation(
        title="Tạo sự kiện lịch",
        description=(
            "Tạo sự kiện mới và gửi nội dung sự kiện tới Google Calendar."
            if sync_google
            else "Tạo sự kiện mới trong lịch lưu trên máy."
        ),
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Bắt đầu", _format_datetime(arguments.get("start_at"))),
            _field("Kết thúc", _format_datetime(arguments.get("end_at"))),
            _field("Địa điểm", _text(arguments, "location", limit=300)),
            _field("Mô tả", _text(arguments, "description", limit=800)),
            _field("Nơi lưu", destination),
        ),
    )


def _update_calendar_event(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Sửa sự kiện lịch local",
        description="Thay nội dung của đúng sự kiện đang lưu trên máy; không gọi Google.",
        risk=risk,
        fields=_fields(
            _field("Sự kiện", _positive_number(arguments, "event_id")),
            _field("Tiêu đề mới", _text(arguments, "title", limit=300)),
            _field("Bắt đầu mới", _format_datetime(arguments.get("start_at"))),
            _field("Kết thúc mới", _format_datetime(arguments.get("end_at"))),
            _field("Địa điểm mới", _text(arguments, "location", limit=300)),
        ),
    )


def _list_calendar_events(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    days = arguments.get("days_ahead", 7)
    days_text = str(days) if type(days) is int and days > 0 else "khoảng thời gian đã chọn"
    return _presentation(
        title="Đọc lịch từ Google Calendar",
        description="Kết nối tới Google Calendar để lấy các sự kiện sắp tới.",
        risk=risk,
        fields=_fields(
            _field("Khoảng thời gian", f"{days_text} ngày tới"),
            _field("Nơi kết nối", "Google Calendar"),
        ),
    )


def _delete_calendar_event(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Xóa sự kiện lịch",
        description="Xóa vĩnh viễn sự kiện đã chọn khỏi lịch trên máy.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Bắt đầu", _format_datetime(arguments.get("start_at"))),
            _field("Kết thúc", _format_datetime(arguments.get("end_at"))),
            _field("Địa điểm", _text(arguments, "location", limit=300)),
            _field("Sự kiện", _positive_number(arguments, "event_id")),
        ),
        can_approve=bool(_text(arguments, "title") and _text(arguments, "start_at")),
    )


def _schedule_task(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    daily_at = _text(arguments, "daily_at", limit=40)
    run_at = _format_datetime(arguments.get("run_at"))
    when = f"Hằng ngày lúc {daily_at}" if daily_at else run_at
    channel = {
        "notification": "Gửi thông báo trên máy",
        "agent": "Để trợ lý xử lý tự động khi đến giờ",
    }.get(_text(arguments, "channel", limit=40) or "notification", "Kênh đã chọn")
    return _presentation(
        title="Lên lịch nhắc hoặc tác vụ",
        description="Lưu một lịch chạy mới và kích hoạt nội dung vào thời điểm đã chọn.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Nội dung sẽ dùng", _text(arguments, "prompt", limit=1_000)),
            _field("Thời điểm", when),
            _field("Cách thực hiện", channel),
        ),
    )


def _cancel_scheduled_task(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Hủy tác vụ đã lên lịch",
        description="Ngăn tác vụ đang chờ chạy vào thời điểm đã đặt.",
        risk=risk,
        fields=_fields(_field("Tác vụ", _positive_number(arguments, "task_id"))),
    )


def _delete_scheduled_task(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Xóa lịch sử tác vụ",
        description="Xóa vĩnh viễn tác vụ đã kết thúc khỏi lịch sử trên máy.",
        risk=risk,
        fields=_fields(_field("Tác vụ", _positive_number(arguments, "task_id"))),
    )


def _update_profile(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    preference_name = _text(arguments, "preference_key", limit=160)
    preference_value = _text(arguments, "preference_value", limit=500)
    preference = (
        f"{preference_name}: {preference_value}"
        if preference_name and preference_value
        else preference_name or preference_value
    )
    return _presentation(
        title="Cập nhật hồ sơ cá nhân",
        description="Thay đổi thông tin trợ lý lưu về bạn trên máy này.",
        risk=risk,
        fields=_fields(
            _field("Tên", _text(arguments, "name", limit=200)),
            _field("Múi giờ", _text(arguments, "timezone", limit=120)),
            _field("Ngôn ngữ", _text(arguments, "language", limit=80)),
            _field("Sở thích", preference, limit=700),
        ),
    )


def _save_research_note(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Lưu ghi chú nghiên cứu vào Obsidian",
        description="Tạo một ghi chú nghiên cứu mới trong kho Obsidian trên máy.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=300)),
            _field("Nội dung sẽ lưu", _text(arguments, "content", limit=1_000)),
            _field("Nguồn", _sources(arguments), limit=1_000),
            _field("Thẻ", _tags(arguments)),
        ),
    )


def _web_search(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    max_results = arguments.get("max_results", 5)
    result_count = str(max_results) if type(max_results) is int and max_results > 0 else "mặc định"
    return _presentation(
        title="Tìm kiếm trên web",
        description="Gửi cụm từ dưới đây tới dịch vụ tìm kiếm công khai.",
        risk=risk,
        fields=_fields(
            _field("Cụm từ sẽ gửi", _text(arguments, "query", limit=1_000)),
            _field("Số kết quả tối đa", result_count),
            _field("Nơi nhận", "Dịch vụ tìm kiếm công khai"),
        ),
    )


def _create_project(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Tạo Project",
        description="Lưu Project mới vào database local.",
        risk=risk,
        fields=_fields(
            _field("Tiêu đề", _text(arguments, "title", limit=180)),
            _field("Kết quả mong muốn", _text(arguments, "goal", limit=1_200)),
            _field("Mô tả", _text(arguments, "description", limit=1_200)),
            _field("Hạn", _format_datetime(arguments.get("due_at"))),
            _field("Phân loại", _text(arguments, "data_class", limit=40)),
            _field("Trạng thái ban đầu", "active"),
        ),
    )


def _update_project(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Cập nhật Project",
        description="Thay nội dung Project bằng đúng các giá trị dưới đây.",
        risk=risk,
        fields=_fields(
            _field("Project", _positive_number(arguments, "project_id")),
            _field("Tiêu đề", _text(arguments, "title", limit=180)),
            _field("Kết quả mong muốn", _text(arguments, "goal", limit=1_200)),
            _field("Mô tả", _text(arguments, "description", limit=1_200)),
            _field("Hạn", _format_datetime(arguments.get("due_at")) or "Không đặt"),
        ),
    )


def _change_project_status(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    target = _text(arguments, "target_status", limit=40)
    status = {
        "active": "Đang thực hiện",
        "paused": "Tạm dừng",
        "completed": "Hoàn thành",
        "archived": "Lưu trữ",
    }.get(target, "Không xác định")
    return _presentation(
        title="Đổi trạng thái mục tiêu",
        description="Cập nhật mục tiêu sang trạng thái bên dưới.",
        risk=risk,
        fields=_fields(
            _field("Mục tiêu", _positive_number(arguments, "project_id")),
            _field("Trạng thái mới", status),
        ),
    )


def _change_project_data_class(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Đổi phân loại Project",
        description=("Thay đổi canonical classification. Package hoặc receipt cũ sẽ bị stale."),
        risk=risk,
        fields=_fields(
            _field("Project", _positive_number(arguments, "project_id")),
            _field("Phân loại mới", _text(arguments, "data_class", limit=40)),
        ),
    )


def _create_project_milestone(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Thêm milestone",
        description="Lưu một milestone mới vào Project đã chọn.",
        risk=risk,
        fields=_fields(
            _field("Project", _positive_number(arguments, "project_id")),
            _field("Tiêu đề", _text(arguments, "title", limit=180)),
            _field("Thứ tự", _positive_number(arguments, "sequence")),
            _field("Hạn", _format_datetime(arguments.get("due_at"))),
        ),
    )


def _change_project_milestone_status(
    arguments: Mapping[str, Any], risk: str
) -> ApprovalPresentation:
    return _presentation(
        title="Đổi trạng thái milestone",
        description="Cập nhật trạng thái milestone trong Project local.",
        risk=risk,
        fields=_fields(
            _field("Project", _positive_number(arguments, "project_id")),
            _field("Milestone", _positive_number(arguments, "milestone_id")),
            _field("Trạng thái mới", _text(arguments, "target_status", limit=40)),
        ),
    )


def _link_todo_to_project(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Liên kết Todo với Project",
        description="Tạo hoặc cập nhật relation local; nội dung Todo không bị sửa.",
        risk=risk,
        fields=_fields(
            _field("Project", _positive_number(arguments, "project_id")),
            _field("Todo", _positive_number(arguments, "todo_id")),
            _field("Milestone", _positive_number(arguments, "milestone_id")),
        ),
    )


def _record_focus_session(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Lưu Focus session",
        description="Ghi đúng một phiên đã kết thúc vào Activity History backend local.",
        risk=risk,
        fields=_fields(
            _field("Ngày", _text(arguments, "local_date", limit=10)),
            _field("Múi giờ", _text(arguments, "timezone_name", limit=64)),
            _field("Todo", _optional_positive_number(arguments, "todo_id")),
            _field("Project", _optional_positive_number(arguments, "project_id")),
            _field("Bắt đầu", _format_datetime(arguments.get("started_at"))),
            _field("Kết thúc", _format_datetime(arguments.get("ended_at"))),
            _field("Thời lượng (giây)", _nonnegative_number(arguments, "duration_seconds")),
            _field("Trạng thái kết thúc", _text(arguments, "end_status", limit=24)),
            _field("Reflection", _text(arguments, "reflection", limit=1_000)),
        ),
    )


def _set_daily_focus_target(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Lưu mục tiêu Focus theo ngày",
        description="Ghi mục tiêu dùng để đánh giá ngày đạt hoặc chưa đạt.",
        risk=risk,
        fields=_fields(
            _field("Ngày", _text(arguments, "local_date", limit=10)),
            _field("Múi giờ", _text(arguments, "timezone_name", limit=64)),
            _field("Số phiên mục tiêu", _positive_number(arguments, "target_sessions")),
        ),
    )


def _clear_daily_focus_target(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Bỏ mục tiêu Focus theo ngày",
        description="Ngày này sẽ trở về trạng thái chưa ghi nhận mục tiêu.",
        risk=risk,
        fields=_fields(
            _field("Ngày", _text(arguments, "local_date", limit=10)),
            _field("Múi giờ", _text(arguments, "timezone_name", limit=64)),
            _field("Số phiên mục tiêu hiện tại", _positive_number(arguments, "target_sessions")),
        ),
    )


def _capture_inbox_item(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    input_type = _text(arguments, "input_type", limit=32)
    return _presentation(
        title="Lưu vào Local Inbox",
        description="Lưu đúng nội dung hiển thị vào vùng tiếp nhận chưa phân loại trên máy.",
        risk=risk,
        fields=_fields(
            _field(
                "Loại input",
                "Bản ghi giọng nói" if input_type == "voice_transcript" else "Text",
            ),
            _field("Nội dung sẽ lưu", _text(arguments, "content", limit=1_200)),
        ),
    )


def _inbox_state_change(
    arguments: Mapping[str, Any],
    risk: str,
    *,
    title: str,
    description: str,
) -> ApprovalPresentation:
    return _presentation(
        title=title,
        description=description,
        risk=risk,
        fields=_fields(
            _field("Inbox item", _positive_number(arguments, "item_id")),
            _field("Nội dung", _text(arguments, "content", limit=1_200)),
        ),
    )


def _review_inbox_item(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _inbox_state_change(
        arguments,
        risk,
        title="Đánh dấu Inbox item là đã xem",
        description="Chuyển item từ new sang reviewed; nội dung không bị sửa.",
    )


def _archive_inbox_item(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _inbox_state_change(
        arguments,
        risk,
        title="Lưu trữ Inbox item",
        description="Chuyển item new/reviewed sang archived; không xóa vĩnh viễn.",
    )


def _convert_inbox_to_todo(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Chuyển Inbox item thành Todo",
        description="Tạo đúng một Todo local và đánh dấu Inbox item là converted.",
        risk=risk,
        fields=_fields(
            _field("Inbox item", _positive_number(arguments, "item_id")),
            _field("Tiêu đề Todo", _text(arguments, "title", limit=180)),
            _field("Mô tả Todo", _text(arguments, "description", limit=1_300)),
            _field("Thời hạn", _format_datetime(arguments.get("due_at")) or "Không đặt"),
        ),
    )


def _convert_inbox_to_note(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Chuyển Inbox item thành Note",
        description="Tạo đúng một Note local và đánh dấu Inbox item là converted.",
        risk=risk,
        fields=_fields(
            _field("Inbox item", _positive_number(arguments, "item_id")),
            _field("Tiêu đề Note", _text(arguments, "title", limit=180)),
            _field("Nội dung Note", _text(arguments, "content", limit=1_200)),
        ),
    )


def _link_inbox_to_project(arguments: Mapping[str, Any], risk: str) -> ApprovalPresentation:
    return _presentation(
        title="Gắn Inbox item với Project",
        description="Lưu một relation local và đánh dấu Inbox item là converted.",
        risk=risk,
        fields=_fields(
            _field("Inbox item", _positive_number(arguments, "item_id")),
            _field("Project", _text(arguments, "project_title", limit=180)),
            _field("Nội dung được gắn", _text(arguments, "content", limit=1_200)),
        ),
    )


_BUILDERS: dict[
    str,
    Callable[[Mapping[str, Any], str], ApprovalPresentation],
] = {
    "add_todo": _add_todo,
    "update_todo": _update_todo,
    "complete_todo": _complete_todo,
    "archive_todo": _archive_todo,
    "restore_archived_todo": _restore_todo,
    "delete_completed_todo": _delete_completed_todo,
    "delete_todo": _delete_todo,
    "record_focus_session": _record_focus_session,
    "set_daily_focus_target": _set_daily_focus_target,
    "clear_daily_focus_target": _clear_daily_focus_target,
    "set_todo_reminder": _set_todo_reminder,
    "clear_todo_reminder": _clear_todo_reminder,
    "create_note": _create_note,
    "delete_note": _delete_note,
    "save_memory": _save_memory,
    "delete_memory": _delete_memory,
    "create_calendar_event": _create_calendar_event,
    "update_calendar_event": _update_calendar_event,
    "list_calendar_events": _list_calendar_events,
    "delete_calendar_event": _delete_calendar_event,
    "schedule_task": _schedule_task,
    "cancel_scheduled_task": _cancel_scheduled_task,
    "delete_scheduled_task": _delete_scheduled_task,
    "update_profile": _update_profile,
    "save_research_note": _save_research_note,
    "web_search": _web_search,
    "create_project": _create_project,
    "update_project": _update_project,
    "change_project_status": _change_project_status,
    "change_project_data_class": _change_project_data_class,
    "create_project_milestone": _create_project_milestone,
    "change_project_milestone_status": _change_project_milestone_status,
    "link_todo_to_project": _link_todo_to_project,
    "capture_inbox_item": _capture_inbox_item,
    "review_inbox_item": _review_inbox_item,
    "archive_inbox_item": _archive_inbox_item,
    "convert_inbox_to_todo": _convert_inbox_to_todo,
    "convert_inbox_to_note": _convert_inbox_to_note,
    "link_inbox_to_project": _link_inbox_to_project,
}


def _connector_presentation(
    tool_name: str,
    arguments: Mapping[str, Any],
    risk: str,
) -> ApprovalPresentation:
    raw_agent_id = tool_name.removeprefix(_DELEGATION_PREFIX)
    agent_name = re.sub(r"[_-]+", " ", raw_agent_id).strip()
    agent_name = _plain_text(agent_name, limit=120) or "được kết nối"
    destination = "Bên ngoài máy này" if risk == "external" else "Trên máy này"
    return _presentation(
        title="Gửi yêu cầu tới Agent được kết nối",
        description="Chuyển đúng một nhiệm vụ tư vấn tới Agent khác; Agent đó không nhận quyền của trợ lý chính.",
        risk=risk,
        fields=_fields(
            _field("Agent", agent_name),
            _field("Nội dung sẽ gửi", _text(arguments, "task", limit=1_000)),
            _field("Nơi xử lý", destination),
        ),
    )


def _mcp_presentation(
    arguments: Mapping[str, Any],
    risk: str,
    scope: str,
) -> ApprovalPresentation:
    if scope.startswith("mcp:local_file_read@"):
        return _presentation(
            title="Đọc tệp bằng kết nối mở rộng",
            description="Đọc một tệp văn bản trong thư mục trên máy đã được giới hạn trước.",
            risk=risk,
            fields=_fields(
                _field("Tệp được yêu cầu", _text(arguments, "path", limit=600)),
                _field("Nơi xử lý", "Trên máy này"),
            ),
        )
    return _presentation(
        title="Công cụ mở rộng chưa có mô tả an toàn",
        description=(
            "Dashboard chưa có đủ thông tin bằng ngôn ngữ tự nhiên để bạn kiểm "
            "tra hành động này. Hãy từ chối và chỉ thử lại sau khi bổ sung mô tả."
        ),
        risk=risk,
        can_approve=False,
    )


def build_approval_presentation(
    tool_name: str,
    arguments: Mapping[str, Any],
    *,
    risk: str,
    scope: str,
) -> ApprovalPresentation:
    """Create the immutable human snapshot for one validated tool call."""

    builder = _BUILDERS.get(tool_name)
    if builder is not None:
        return builder(arguments, risk)
    if tool_name.startswith(_DELEGATION_PREFIX):
        return _connector_presentation(tool_name, arguments, risk)
    if tool_name.startswith(_MCP_PREFIX):
        return _mcp_presentation(arguments, risk, scope)
    return _presentation(
        title="Hành động chưa có mô tả an toàn",
        description=(
            "Giao diện chưa thể giải thích rõ hành động này bằng ngôn ngữ tự "
            "nhiên. Hành động chưa được thực hiện; hãy từ chối."
        ),
        risk=risk,
        can_approve=False,
    )


def format_approval_request(
    actions: Sequence[tuple[ApprovalPresentation, bool]],
    *,
    prefix: str = "",
) -> str:
    """Render a plain-text approval prompt without execution identifiers."""

    count = len(actions)
    lines = [prefix] if prefix else []
    lines.append(
        f"Cần phê duyệt: có {count} hành động đang chờ bạn xác nhận. "
        "Chưa có dữ liệu nào bị thay đổi."
    )
    for index, (presentation, _) in enumerate(actions, start=1):
        lines.append(f"{index}. {presentation.title}")
        lines.append(f"   {presentation.description}")
        for field in presentation.fields:
            lines.append(f"   {field.label}: {field.value}")
        lines.append(f"   Tác động: {presentation.impact}")
    if any(presentation.can_approve for presentation, _ in actions):
        choices = "“Cho phép lần này” hoặc “Từ chối”"
        if any(presentation.can_approve and allow_always for presentation, allow_always in actions):
            choices = "“Cho phép lần này”, “Luôn cho phép trên máy này” hoặc “Từ chối”"
        lines.append(f"Hãy chọn {choices} cho từng hành động.")
    else:
        lines.append("Các hành động này chưa có mô tả đủ rõ; hãy chọn “Từ chối”.")
    return "\n".join(lines)
