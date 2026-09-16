"""Approval copy is semantic, bounded and separate from execution metadata."""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.core.approval_presentation import (
    build_approval_presentation,
    format_approval_request,
)


@pytest.mark.parametrize(
    ("tool_name", "arguments", "risk", "expected_title"),
    (
        (
            "add_todo",
            {
                "title": "Gửi báo cáo",
                "description": "Bản tổng hợp tuần",
                "due_at": "2026-07-30T09:00:00+07:00",
            },
            "local_write",
            "Thêm việc cần làm",
        ),
        (
            "complete_todo",
            {"todo_id": 23},
            "local_write",
            "Đánh dấu việc là đã hoàn thành",
        ),
        (
            "archive_todo",
            {"todo_id": 23},
            "local_write",
            "Lưu trữ việc đã hoàn thành",
        ),
        (
            "restore_archived_todo",
            {"todo_id": 23},
            "local_write",
            "Khôi phục việc đã lưu trữ",
        ),
        (
            "delete_completed_todo",
            {"todo_id": 23},
            "destructive",
            "Xóa việc đã hoàn thành",
        ),
        (
            "delete_todo",
            {"todo_id": 7},
            "destructive",
            "Xóa việc cần làm",
        ),
        (
            "set_todo_reminder",
            {"todo_id": 9, "remind_at": "2026-07-30T08:15:00+07:00"},
            "local_write",
            "Đặt giờ nhắc cho việc cần làm",
        ),
        (
            "clear_todo_reminder",
            {"todo_id": 9},
            "local_write",
            "Gỡ giờ nhắc",
        ),
        (
            "create_note",
            {"title": "Ý tưởng", "content": "Nội dung", "tags": ["công việc"]},
            "local_write",
            "Tạo ghi chú",
        ),
        (
            "delete_note",
            {"note_id": 5},
            "destructive",
            "Xóa ghi chú",
        ),
        (
            "save_memory",
            {"content": "Thích báo cáo ngắn", "category": "preference"},
            "local_write",
            "Lưu vào bộ nhớ dài hạn",
        ),
        (
            "delete_memory",
            {"memory_id": 8},
            "destructive",
            "Xóa khỏi bộ nhớ dài hạn",
        ),
        (
            "create_calendar_event",
            {
                "title": "Họp tuần",
                "start_at": "2026-07-30T10:00:00+07:00",
                "location": "Phòng họp",
                "sync_google": True,
            },
            "external",
            "Tạo sự kiện lịch",
        ),
        (
            "list_calendar_events",
            {"days_ahead": 14},
            "external",
            "Đọc lịch từ Google Calendar",
        ),
        (
            "delete_calendar_event",
            {"event_id": 4, "title": "Canonical event", "start_at": "2026-09-16T09:00:00+07:00"},
            "destructive",
            "Xóa sự kiện lịch",
        ),
        (
            "schedule_task",
            {
                "title": "Đứng dậy vận động",
                "prompt": "Nhắc tôi nghỉ mắt",
                "daily_at": "09:00",
                "channel": "notification",
            },
            "external",
            "Lên lịch nhắc hoặc tác vụ",
        ),
        (
            "cancel_scheduled_task",
            {"task_id": 12},
            "destructive",
            "Hủy tác vụ đã lên lịch",
        ),
        (
            "delete_scheduled_task",
            {"task_id": 12},
            "destructive",
            "Xóa lịch sử tác vụ",
        ),
        (
            "update_profile",
            {"timezone": "Asia/Ho_Chi_Minh", "language": "vi"},
            "local_write",
            "Cập nhật hồ sơ cá nhân",
        ),
        (
            "save_research_note",
            {
                "title": "Tổng hợp",
                "content": "Kết quả nghiên cứu",
                "sources": ["https://example.com/source"],
                "tags": ["research"],
            },
            "local_write",
            "Lưu ghi chú nghiên cứu vào Obsidian",
        ),
        (
            "web_search",
            {"query": "thời tiết Hà Nội", "max_results": 5},
            "external",
            "Tìm kiếm trên web",
        ),
    ),
)
def test_builtin_approval_presentations_are_natural_and_hide_machine_fields(
    tool_name: str,
    arguments: dict[str, Any],
    risk: str,
    expected_title: str,
) -> None:
    presentation = build_approval_presentation(
        tool_name,
        arguments,
        risk=risk,
        scope="machine-scope",
    )

    public = presentation.to_public_dict()
    rendered = json.dumps(public, ensure_ascii=False)
    assert presentation.title == expected_title
    assert presentation.can_approve
    assert presentation.description
    assert presentation.impact
    assert tool_name not in rendered
    assert "machine-scope" not in rendered
    assert risk not in rendered
    assert "arguments" not in rendered


def test_dynamic_connector_has_a_natural_outbound_preview() -> None:
    presentation = build_approval_presentation(
        "delegate_agent_research_helper",
        {"task": "Tổng hợp các nguồn công khai"},
        risk="external",
        scope="agent:research_helper:provider:remote",
    )
    rendered = json.dumps(presentation.to_public_dict(), ensure_ascii=False)

    assert presentation.can_approve
    assert presentation.title == "Gửi yêu cầu tới Agent được kết nối"
    assert "Tổng hợp các nguồn công khai" in rendered
    assert "Bên ngoài máy này" in rendered
    assert "delegate_agent" not in rendered
    assert "provider" not in rendered


def test_trusted_local_file_mcp_has_a_natural_path_preview() -> None:
    presentation = build_approval_presentation(
        "mcp_local_files_read_file",
        {"path": "reports/today.txt"},
        risk="privileged",
        scope=(
            "mcp:local_file_read@READ_FILE_ROOTS[0](workspace):"
            "root_ref=hidden:policy=builtin.local_files.v2@rev2"
        ),
    )
    rendered = json.dumps(presentation.to_public_dict(), ensure_ascii=False)

    assert presentation.can_approve
    assert presentation.title == "Đọc tệp bằng kết nối mở rộng"
    assert "reports/today.txt" in rendered
    assert "mcp_" not in rendered
    assert "READ_FILE_ROOTS" not in rendered
    assert "root_ref" not in rendered


@pytest.mark.parametrize(
    ("tool_name", "scope"),
    (
        ("future_privileged_action", "private:scope"),
        ("mcp_third_party_run", "third-party:fingerprint"),
    ),
)
def test_unknown_authority_fails_closed_without_echoing_identifiers(
    tool_name: str,
    scope: str,
) -> None:
    presentation = build_approval_presentation(
        tool_name,
        {"command": "unsafe --flag", "secret": "do-not-render"},
        risk="privileged",
        scope=scope,
    )
    rendered = json.dumps(presentation.to_public_dict(), ensure_ascii=False)

    assert not presentation.can_approve
    assert "từ chối" in presentation.description.casefold()
    assert tool_name not in rendered
    assert scope not in rendered
    assert "unsafe --flag" not in rendered
    assert "do-not-render" not in rendered


def test_plain_prompt_contains_decision_context_but_no_execution_code() -> None:
    presentation = build_approval_presentation(
        "add_todo",
        {"title": "Mua sữa"},
        risk="local_write",
        scope="local",
    )
    response = format_approval_request([(presentation, True)])

    assert "Cần phê duyệt" in response
    assert "Mua sữa" in response
    assert "Cho phép lần này" in response
    assert "Luôn cho phép trên máy này" in response
    assert "add_todo" not in response
    assert "local_write" not in response
    assert "scope" not in response
    assert "args=" not in response
    assert "{" not in response
    assert "`" not in response
