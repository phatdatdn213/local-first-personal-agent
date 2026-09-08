"""Read-only inventory for Agent-managed Obsidian research notes."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.core.todo_request import MAX_SQLITE_ROWID
from src.memory.store import DataStore

MAX_RESEARCH_QUERY_CHARS = 160
MAX_RESEARCH_PAGE_SIZE = 50
MAX_RESEARCH_OFFSET = 10_000
MAX_RESEARCH_FILE_BYTES = 64 * 1024
_RESEARCH_SLUG = re.compile(r"^research-[0-9a-f]{32}$")


def _tags_from_row(row: dict[str, Any]) -> list[str] | None:
    raw = row.get("tags")
    if not isinstance(raw, str):
        return None
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if (
        not isinstance(values, list)
        or len(values) > 13
        or any(not isinstance(value, str) or not value or len(value) > 64 for value in values)
    ):
        return None
    return values


def _is_managed_research(row: dict[str, Any], tags: list[str] | None) -> bool:
    slug = row.get("slug")
    return (
        isinstance(slug, str)
        and _RESEARCH_SLUG.fullmatch(slug) is not None
        and tags is not None
        and "research" in {tag.casefold() for tag in tags}
    )


def _public_sources(frontmatter: dict[str, Any]) -> list[str]:
    raw_sources = frontmatter.get("sources")
    if not isinstance(raw_sources, list) or len(raw_sources) > 20:
        return []
    sources: list[str] = []
    for value in raw_sources:
        if not isinstance(value, str) or len(value) > 2_048:
            return []
        try:
            parsed = urlsplit(value)
        except ValueError:
            return []
        if (
            parsed.scheme.casefold() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return []
        sources.append(value)
    return sources


def _body_sources(content: str) -> tuple[str, list[str]]:
    source_heading = content.rfind("\n## Nguồn\n")
    if source_heading < 0:
        return content.rstrip(), []
    body = content[:source_heading].rstrip()
    source_lines = content[source_heading + len("\n## Nguồn\n") :].strip().splitlines()
    candidates = [
        line[3:-1] for line in source_lines if line.startswith("- <") and line.endswith(">")
    ]
    return body, _public_sources({"sources": candidates})


def _parse_agent_markdown(markdown: str) -> tuple[str, list[str]] | None:
    if not markdown.startswith("---\n"):
        return None
    boundary = markdown.find("\n---\n", 4)
    if boundary < 0:
        return None
    frontmatter: dict[str, Any] = {}
    for line in markdown[4:boundary].splitlines():
        key, separator, raw_value = line.partition(":")
        if not separator or key in frontmatter:
            return None
        value = raw_value.strip()
        if key in {"tags", "sources", "created_at"}:
            try:
                frontmatter[key] = json.loads(value)
            except (TypeError, ValueError):
                return None
        else:
            frontmatter[key] = value
    if (
        frontmatter.get("type") not in {"research", "note"}
        or frontmatter.get("source") != "public_research"
    ):
        return None

    content = markdown[boundary + 5 :].lstrip("\n")
    if content.startswith("# "):
        _, _, content = content.partition("\n")
        content = content.lstrip("\n")
    content, body_sources = _body_sources(content)
    if not content:
        return None
    return content, body_sources or _public_sources(frontmatter)


class ResearchLibraryService:
    """Expose only validated research notes registered by the Agent."""

    def __init__(self, store: DataStore, notes_dir: Path) -> None:
        self._store = store
        self._notes_dir = Path(notes_dir)

    @staticmethod
    def _summary(row: dict[str, Any], tags: list[str]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "tags": tags,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list(
        self,
        *,
        query: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> dict[str, Any]:
        normalized_query = query.strip().casefold()
        if len(normalized_query) > MAX_RESEARCH_QUERY_CHARS:
            raise ValueError("Research query không hợp lệ.")
        if not 1 <= limit <= MAX_RESEARCH_PAGE_SIZE or not 0 <= offset <= MAX_RESEARCH_OFFSET:
            raise ValueError("Research page không hợp lệ.")

        root_result = self._root_descriptor()
        if root_result is None:
            return {"items": [], "has_more": False}
        root, root_descriptor = root_result
        os.close(root_descriptor)

        matched: list[dict[str, Any]] = []
        for row in self._store.list_notes():
            tags = _tags_from_row(row)
            if not _is_managed_research(row, tags):
                continue
            assert tags is not None
            slug = row["slug"]
            if Path(str(row.get("file_path", ""))) != root / f"{slug}.md":
                continue
            searchable = " ".join([str(row.get("title", "")), *tags]).casefold()
            if normalized_query and normalized_query not in searchable:
                continue
            matched.append(self._summary(row, tags))
        page = matched[offset : offset + limit + 1]
        return {
            "items": page[:limit],
            "has_more": len(page) > limit,
        }

    def _root_descriptor(self) -> tuple[Path, int] | None:
        try:
            if self._notes_dir.is_symlink():
                return None
            root = self._notes_dir.resolve(strict=True)
            flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
            flags |= getattr(os, "O_DIRECTORY", 0)
            flags |= getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(root, flags)
            root_stat = os.fstat(descriptor)
            if not stat.S_ISDIR(root_stat.st_mode):
                os.close(descriptor)
                return None
            return root, descriptor
        except (OSError, RuntimeError):
            return None

    @staticmethod
    def _read_file(root_descriptor: int, filename: str) -> str | None:
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(filename, flags, dir_fd=root_descriptor)
        except OSError:
            return None
        try:
            file_stat = os.fstat(descriptor)
            if (
                not stat.S_ISREG(file_stat.st_mode)
                or file_stat.st_nlink != 1
                or file_stat.st_size > MAX_RESEARCH_FILE_BYTES
            ):
                return None
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(descriptor, min(16_384, MAX_RESEARCH_FILE_BYTES + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_RESEARCH_FILE_BYTES:
                    return None
            try:
                return b"".join(chunks).decode("utf-8")
            except UnicodeDecodeError:
                return None
        finally:
            os.close(descriptor)

    def get(self, note_id: int) -> dict[str, Any] | None:
        if type(note_id) is not int or not 1 <= note_id <= MAX_SQLITE_ROWID:
            return None
        row = self._store.get_note_by_id(note_id)
        if row is None:
            return None
        tags = _tags_from_row(row)
        if not _is_managed_research(row, tags):
            return None
        assert tags is not None
        root_result = self._root_descriptor()
        if root_result is None:
            return None
        root, root_descriptor = root_result
        try:
            slug = row["slug"]
            expected_path = root / f"{slug}.md"
            if Path(str(row.get("file_path", ""))) != expected_path:
                return None
            markdown = self._read_file(root_descriptor, f"{slug}.md")
        finally:
            os.close(root_descriptor)
        if markdown is None:
            return None
        parsed = _parse_agent_markdown(markdown)
        if parsed is None:
            return None
        content, sources = parsed
        return {
            **self._summary(row, tags),
            "content": content,
            "sources": sources,
        }


__all__ = [
    "MAX_RESEARCH_OFFSET",
    "MAX_RESEARCH_PAGE_SIZE",
    "MAX_RESEARCH_QUERY_CHARS",
    "ResearchLibraryService",
]
