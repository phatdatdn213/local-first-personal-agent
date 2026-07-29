"""Bounded, deterministic literal search inside explicitly allowed local roots."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from src.core.approval import RiskLevel
from src.core.local_files import (
    MAX_LOCAL_ROOTS,
    is_sensitive_path,
    is_within,
    resolve_allowed_roots,
)
from src.core.search_request import MAX_QUERY_CHARS
from src.core.types import DataClassification, ToolResult
from src.tools.base import Tool

MAX_PATH_CHARS = 1_024
MAX_DIRECTORIES_SCANNED = 500
MAX_ENTRIES_SCANNED = 5_000
MAX_FILES_SCANNED = 1_000
MAX_FILE_BYTES = 256_000
MAX_TOTAL_BYTES = 4_000_000
MAX_SCAN_SECONDS = 5.0
MAX_MATCHES = 50
DEFAULT_MAX_RESULTS = 20
MAX_LINE_CHARS = 500
MAX_OUTPUT_CHARS = 16_000

_INVALID_SCOPE_ERROR = "Phạm vi tìm kiếm không hợp lệ."
_BLOCKED_SCOPE_ERROR = "Phạm vi tìm kiếm bị chặn bởi chính sách bảo mật."
_INACCESSIBLE_SCOPE_ERROR = "Không thể truy cập phạm vi tìm kiếm."
_INVALID_QUERY_ERROR = "Truy vấn tìm kiếm không hợp lệ."
_NO_RESULTS = "Không tìm thấy kết quả."
_LIMIT_NOTICE = "[Kết quả chưa đầy đủ: đã đạt giới hạn tìm kiếm.]"


@dataclass(frozen=True)
class _Match:
    root_index: int
    relative_path: str
    line_number: int
    excerpt: str


@dataclass
class _ScanControl:
    cancel_event: threading.Event
    deadline: float
    directories_scanned: int = 0
    entries_scanned: int = 0
    limited: bool = False

    def abort_requested(self) -> bool:
        return self.cancel_event.is_set() or time.monotonic() >= self.deadline

    def should_stop(self) -> bool:
        if self.abort_requested():
            self.limited = True
        return self.limited

    def enter_directory(self) -> bool:
        if self.should_stop() or self.directories_scanned >= MAX_DIRECTORIES_SCANNED:
            self.limited = True
            return False
        self.directories_scanned += 1
        return True

    def enter_entry(self) -> bool:
        if self.should_stop() or self.entries_scanned >= MAX_ENTRIES_SCANNED:
            self.limited = True
            return False
        self.entries_scanned += 1
        return True


def _is_hidden_or_sensitive(relative_path: Path) -> bool:
    return any(part.startswith(".") for part in relative_path.parts) or is_sensitive_path(
        relative_path
    )


def _contains_symlink(root: Path, relative_path: Path) -> bool:
    current = root
    try:
        for part in relative_path.parts:
            current = current / part
            if current.is_symlink():
                return True
    except OSError:
        return True
    return False


def _safe_fragment(value: str) -> str:
    return "".join(
        " " if ord(character) < 32 or ord(character) == 127 else character for character in value
    )


def _excerpt(line: str, match_index: int) -> str:
    if len(line) <= MAX_LINE_CHARS:
        return _safe_fragment(line)

    context_before = MAX_LINE_CHARS // 3
    start = max(0, match_index - context_before)
    end = min(len(line), start + MAX_LINE_CHARS)
    start = max(0, end - MAX_LINE_CHARS)
    prefix = "..." if start else ""
    suffix = "..." if end < len(line) else ""
    return prefix + _safe_fragment(line[start:end]) + suffix


def _render_matches(
    matches: list[_Match],
    *,
    output_limit: int = MAX_OUTPUT_CHARS,
) -> tuple[str, int]:
    rendered_lines: list[str] = []
    rendered_chars = 0
    output_limit = max(0, output_limit)
    for match in matches:
        root_index = match.root_index + 1
        display_path = _safe_fragment(match.relative_path)
        match_text = f"root[{root_index}]/{display_path}:{match.line_number}: {match.excerpt}"
        item = json.dumps(
            {
                "read_file_args": {
                    "path": match.relative_path,
                    "root_index": root_index,
                },
                "match_text": match_text,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        candidate_length = len(item) + (1 if rendered_lines else 0)
        if rendered_chars + candidate_length > output_limit:
            break
        rendered_lines.append(item)
        rendered_chars += candidate_length
    return "\n".join(rendered_lines), len(rendered_lines)


def _render_meta(*, truncated: bool, message: str, output_limit: int) -> str:
    candidates: tuple[dict[str, Any], ...] = (
        {
            "meta": {
                "truncated": truncated,
                "message": message,
            }
        },
        {"truncated": truncated},
        {},
    )
    for candidate in candidates:
        rendered = json.dumps(
            candidate,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        if len(rendered) <= output_limit:
            return rendered
    return ""


def _render_result(
    matches: list[_Match],
    *,
    scan_limited: bool,
    output_limit: int,
) -> tuple[str, bool]:
    output_limit = max(0, output_limit)
    if not matches:
        message = _LIMIT_NOTICE if scan_limited else _NO_RESULTS
        return (
            _render_meta(
                truncated=scan_limited,
                message=message,
                output_limit=output_limit,
            ),
            scan_limited,
        )

    body, rendered_count = _render_matches(
        matches,
        output_limit=output_limit,
    )
    if not scan_limited and rendered_count == len(matches):
        return body, False

    notice = _render_meta(
        truncated=True,
        message=_LIMIT_NOTICE,
        output_limit=output_limit,
    )
    body_limit = max(0, output_limit - len(notice) - (1 if notice else 0))
    body, _ = _render_matches(
        matches,
        output_limit=body_limit,
    )
    if not body:
        return notice, True
    if not notice:
        return body, True
    return f"{body}\n{notice}", True


class SearchLocalFilesTool(Tool):
    """Search UTF-8 text without sending local content outside the process."""

    name = "search_local_files"
    description = (
        "Tìm chuỗi literal theo từng dòng trong file text UTF-8 thuộc phạm vi local "
        "được phép. Mỗi dòng kết quả là JSON; truyền nguyên object read_file_args "
        "cho read_file. Trường match_text giữ dạng root[n]/path:line để đọc."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Chuỗi literal cần tìm",
                "minLength": 1,
                "maxLength": MAX_QUERY_CHARS,
            },
            "path": {
                "type": "string",
                "description": (
                    "Thư mục con tương đối do người dùng cung cấp rõ ràng. "
                    "Bỏ trống field này để tìm toàn bộ root; không tự đoán "
                    "repository/docs/notes. Chuỗi rỗng được hiểu là '.'."
                ),
                "minLength": 0,
                "maxLength": MAX_PATH_CHARS,
                "default": ".",
            },
            "root_index": {
                "type": "integer",
                "description": (
                    "Chỉ dùng root 1-based khi người dùng cung cấp rõ ràng; "
                    "bỏ trống hoặc dùng 0 để tìm lần lượt mọi root, không tự đoán."
                ),
                "minimum": 0,
                "maximum": MAX_LOCAL_ROOTS,
            },
            "case_sensitive": {
                "type": "boolean",
                "description": "Phân biệt chữ hoa/chữ thường",
                "default": False,
            },
            "max_results": {
                "type": "integer",
                "description": "Số kết quả tối đa",
                "minimum": 1,
                "maximum": MAX_MATCHES,
                "default": DEFAULT_MAX_RESULTS,
            },
        },
        "required": ["query"],
        "additionalProperties": False,
    }
    risk_level = RiskLevel.READ_ONLY
    output_classification = DataClassification.LOCAL_ONLY
    external_data_transfer = False

    def __init__(
        self,
        allowed_roots: list[Path] | None = None,
        *,
        output_limit: int | None = None,
    ) -> None:
        if output_limit is not None and (
            not isinstance(output_limit, int) or isinstance(output_limit, bool) or output_limit < 2
        ):
            raise ValueError("Giới hạn output không hợp lệ.")
        roots = [Path.cwd()] if allowed_roots is None else allowed_roots
        self._allowed_roots = resolve_allowed_roots(roots)
        self._output_limit = output_limit

    async def execute(self, **kwargs: Any) -> ToolResult:
        # A bounded scan can still touch slow storage. Keep it off the agent's
        # event loop and signal the worker if the caller cancels or times out.
        cancel_event = threading.Event()
        try:
            return await asyncio.to_thread(self._execute_sync, kwargs, cancel_event)
        except asyncio.CancelledError:
            cancel_event.set()
            raise

    def _execute_sync(
        self,
        kwargs: dict[str, Any],
        cancel_event: threading.Event,
    ) -> ToolResult:
        query = kwargs.get("query")
        if (
            not isinstance(query, str)
            or not query.strip()
            or len(query) > MAX_QUERY_CHARS
            or "\x00" in query
            or "\n" in query
            or "\r" in query
        ):
            return self._failure(_INVALID_QUERY_ERROR)

        path_value = kwargs.get("path", ".")
        if path_value == "":
            path_value = "."
        if (
            not isinstance(path_value, str)
            or len(path_value) > MAX_PATH_CHARS
            or "\x00" in path_value
        ):
            return self._failure(_INVALID_SCOPE_ERROR)

        case_sensitive = kwargs.get("case_sensitive", False)
        if not isinstance(case_sensitive, bool):
            return self._failure(_INVALID_QUERY_ERROR)

        requested_limit = kwargs.get("max_results", DEFAULT_MAX_RESULTS)
        if (
            not isinstance(requested_limit, int)
            or isinstance(requested_limit, bool)
            or requested_limit < 1
        ):
            return self._failure(_INVALID_QUERY_ERROR)
        result_limit = min(requested_limit, MAX_MATCHES)

        try:
            relative_scope = Path(path_value)
        except (OSError, RuntimeError, ValueError):
            return self._failure(_INVALID_SCOPE_ERROR)
        if relative_scope.is_absolute() or ".." in relative_scope.parts:
            return self._failure(_INVALID_SCOPE_ERROR)
        if _is_hidden_or_sensitive(relative_scope):
            return self._failure(_BLOCKED_SCOPE_ERROR)

        requested_root = kwargs.get("root_index")
        if requested_root == 0:
            requested_root = None
        if requested_root is not None and (
            not isinstance(requested_root, int)
            or isinstance(requested_root, bool)
            or not 1 <= requested_root <= len(self._allowed_roots)
        ):
            return self._failure(_INVALID_SCOPE_ERROR)

        search_roots = self._resolve_search_roots(
            relative_scope,
            root_index=requested_root,
        )
        if not search_roots:
            return self._failure(_INACCESSIBLE_SCOPE_ERROR)

        matches: list[_Match] = []
        seen_files: set[Path] = set()
        files_scanned = 0
        bytes_read = 0
        needle = query if case_sensitive else query.casefold()
        scan_control = _ScanControl(
            cancel_event=cancel_event,
            deadline=time.monotonic() + MAX_SCAN_SECONDS,
        )

        stop = False
        for root_index, allowed_root, search_root in search_roots:
            for candidate, relative_path in self._iter_files(
                search_root,
                allowed_root,
                scan_control,
            ):
                if candidate in seen_files:
                    continue
                seen_files.add(candidate)
                if files_scanned >= MAX_FILES_SCANNED or bytes_read >= MAX_TOTAL_BYTES:
                    stop = True
                    break
                files_scanned += 1

                content, consumed, byte_limited = self._read_utf8(
                    candidate,
                    remaining_bytes=MAX_TOTAL_BYTES - bytes_read,
                )
                bytes_read += consumed
                if content is None:
                    if byte_limited:
                        stop = True
                        break
                    continue

                for line_number, line in enumerate(content.splitlines(), start=1):
                    searchable = line if case_sensitive else line.casefold()
                    match_index = searchable.find(needle)
                    if match_index < 0:
                        continue
                    matches.append(
                        _Match(
                            root_index=root_index,
                            relative_path=relative_path.as_posix(),
                            line_number=line_number,
                            excerpt=_excerpt(line, match_index),
                        )
                    )
                    if len(matches) >= result_limit:
                        stop = True
                        break
                if byte_limited:
                    stop = True
                if stop:
                    break
            if scan_control.limited:
                stop = True
            if stop:
                break

        matches.sort(
            key=lambda match: (
                match.root_index,
                match.relative_path,
                match.line_number,
            )
        )
        output_limit = (
            MAX_OUTPUT_CHARS
            if self._output_limit is None
            else min(MAX_OUTPUT_CHARS, self._output_limit)
        )
        output, output_truncated = _render_result(
            matches,
            scan_limited=stop,
            output_limit=output_limit,
        )
        return ToolResult(
            success=True,
            output=output,
            classification=DataClassification.LOCAL_ONLY,
            truncated=output_truncated,
        )

    def _resolve_search_roots(
        self,
        relative_scope: Path,
        *,
        root_index: int | None,
    ) -> list[tuple[int, Path, Path]]:
        search_roots: list[tuple[int, Path, Path]] = []
        indexed_roots = list(enumerate(self._allowed_roots))
        if root_index is not None:
            indexed_roots = [indexed_roots[root_index - 1]]
        for resolved_index, allowed_root in indexed_roots:
            candidate = allowed_root / relative_scope
            if _contains_symlink(allowed_root, relative_scope):
                continue
            try:
                resolved = candidate.resolve(strict=True)
                relative_resolved = resolved.relative_to(allowed_root)
            except (OSError, RuntimeError, ValueError):
                continue
            if (
                not is_within(resolved, (allowed_root,))
                or _is_hidden_or_sensitive(relative_resolved)
                or is_sensitive_path(resolved)
                or not resolved.is_dir()
            ):
                continue
            search_roots.append((resolved_index, allowed_root, resolved))
        return search_roots

    def _iter_files(
        self,
        search_root: Path,
        allowed_root: Path,
        control: _ScanControl,
    ) -> Iterator[tuple[Path, Path]]:
        pending_directories = [search_root]
        while pending_directories:
            if not control.enter_directory():
                return
            current = pending_directories.pop()
            entries: list[tuple[str, bool, bool, bool]] = []
            entry_limit_reached = False
            try:
                with os.scandir(current) as iterator:
                    for entry in iterator:
                        if not control.enter_entry():
                            if control.abort_requested():
                                return
                            entry_limit_reached = True
                            break
                        try:
                            entries.append(
                                (
                                    entry.name,
                                    entry.is_dir(follow_symlinks=False),
                                    entry.is_file(follow_symlinks=False),
                                    entry.is_symlink(),
                                )
                            )
                        except OSError:
                            continue
            except OSError:
                continue

            child_directories: list[Path] = []
            for name, is_directory, is_file, is_symlink in sorted(entries):
                if control.abort_requested():
                    control.limited = True
                    return
                candidate = current / name
                try:
                    relative = candidate.relative_to(allowed_root)
                except ValueError:
                    continue
                if is_symlink or _is_hidden_or_sensitive(relative) or is_sensitive_path(candidate):
                    continue
                if is_directory:
                    child_directories.append(candidate)
                    continue
                if not is_file:
                    continue
                try:
                    resolved = candidate.resolve(strict=True)
                    if (
                        not is_within(resolved, (allowed_root,))
                        or is_sensitive_path(resolved)
                        or not resolved.is_file()
                    ):
                        continue
                except (OSError, RuntimeError, ValueError):
                    continue
                yield resolved, relative

            if entry_limit_reached:
                return
            pending_directories.extend(reversed(child_directories))

    @staticmethod
    def _read_utf8(
        path: Path,
        *,
        remaining_bytes: int,
    ) -> tuple[str | None, int, bool]:
        if remaining_bytes <= 0:
            return None, 0, True
        try:
            size = path.stat().st_size
            if size < 0 or size > MAX_FILE_BYTES:
                return None, 0, False
            read_limit = min(size, remaining_bytes)
            with path.open("rb") as handle:
                raw = handle.read(read_limit)
        except OSError:
            return None, 0, False

        consumed = len(raw)
        byte_limited = size > remaining_bytes
        if b"\x00" in raw:
            return None, consumed, byte_limited
        try:
            return raw.decode("utf-8"), consumed, byte_limited
        except UnicodeDecodeError:
            return None, consumed, byte_limited

    @staticmethod
    def _failure(error: str) -> ToolResult:
        return ToolResult(
            success=False,
            output="",
            error=error,
            classification=DataClassification.LOCAL_ONLY,
        )
