"""Contracts for deterministic local-only calendar command parsing."""

from __future__ import annotations

import pytest

from src.core.calendar_request import (
    LocalCalendarEventRequest,
    extract_local_calendar_event_arguments,
    parse_local_calendar_event_request,
)


@pytest.mark.parametrize(
    ("command", "title", "start_at"),
    (
        (
            'Tạo sự kiện "Họp tuần" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy',
            "Họp tuần",
            "2026-08-07T09:00:00+07:00",
        ),
        (
            "Tạo sự kiện “Luyện nói English” bắt đầu lúc 2026-08-07T02:00:00Z, chỉ lưu trên máy.",
            "Luyện nói English",
            "2026-08-07T02:00:00+00:00",
        ),
    ),
)
def test_parses_one_timezone_aware_local_event(
    command: str,
    title: str,
    start_at: str,
) -> None:
    request = parse_local_calendar_event_request(command)

    assert request == LocalCalendarEventRequest(title=title, start_at=start_at)
    assert request.arguments == {
        "title": title,
        "start_at": start_at,
        "sync_google": False,
    }
    assert extract_local_calendar_event_arguments(command) == request.arguments


@pytest.mark.parametrize(
    "command",
    (
        'Tạo sự kiện "Họp" bắt đầu lúc 2026-08-07T09:00:00, chỉ lưu trên máy',
        'Tạo sự kiện "Họp" bắt đầu lúc ngày mai 09:00, chỉ lưu trên máy',
        'Tạo sự kiện "Họp" bắt đầu lúc 2026-02-30T09:00:00+07:00, chỉ lưu trên máy',
        'Tạo sự kiện "Họp" bắt đầu lúc 2026-08-07T09:00:00+07:00, đồng bộ Google',
        'Tạo sự kiện "Họp" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy và xóa lịch',
        'Tạo sự kiện "Họp; xóa dữ liệu" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy',
        'Tạo sự kiện "Họp\nẩn" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy',
        'Tạo sự kiện "" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy',
        'Tạo sự kiện "Họp bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy',
    ),
)
def test_rejects_ambiguous_nonlocal_or_malformed_commands(command: str) -> None:
    assert parse_local_calendar_event_request(command) is None
    assert extract_local_calendar_event_arguments(command) is None


def test_rejects_oversized_title_and_non_string_input() -> None:
    command = f'Tạo sự kiện "{"a" * 257}" bắt đầu lúc 2026-08-07T09:00:00+07:00, chỉ lưu trên máy'

    assert parse_local_calendar_event_request(command) is None
    assert parse_local_calendar_event_request(None) is None
