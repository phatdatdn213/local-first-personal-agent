"""Bounded literal lane over approved local knowledge sources."""

from __future__ import annotations

import asyncio
import json
import os
import re
import stat
from pathlib import Path
from typing import Any, Protocol

from src.core.knowledge_search import (
    MAX_KNOWLEDGE_EXCERPT_CHARS,
    MAX_KNOWLEDGE_TITLE_CHARS,
    KnowledgeMatchType,
    KnowledgeSearchItem,
    KnowledgeSource,
    clean_knowledge_text,
    knowledge_source_label,
)
from src.core.local_files import is_within, resolve_allowed_roots
from src.core.types import ToolResult
from src.memory.store import DataStore
from src.services.research_library import (
    MAX_RESEARCH_PAGE_SIZE,
    ResearchLibraryService,
)
from src.tools.builtin.search_local_files import SearchLocalFilesTool

MAX_REGISTERED_ROWS_SCANNED = 500
MAX_REGISTERED_FILES_READ = 24
MAX_REGISTERED_FILE_BYTES = 64 * 1024
MAX_REGISTERED_TOTAL_BYTES = 512 * 1024

_FILE_MATCH = re.compile(r"^root\[(?P<root>\d+)]/.+:(?P<line>\d+): (?P<excerpt>.*)$")


class FileLiteralSearch(Protocol):
    async def execute(self, **kwargs: Any) -> ToolResult: ...


def _literal_excerpt(content: str, normalized_query: str) -> str:
    flattened = " ".join(content.split())
    match_index = flattened.casefold().find(normalized_query)
    if match_index < 0:
        return flattened[:MAX_KNOWLEDGE_EXCERPT_CHARS]
    context = MAX_KNOWLEDGE_EXCERPT_CHARS // 3
    start = max(0, match_index - context)
    end = min(len(flattened), start + MAX_KNOWLEDGE_EXCERPT_CHARS)
    start = max(0, end - MAX_KNOWLEDGE_EXCERPT_CHARS)
    return ("…" if start else "") + flattened[start:end] + ("…" if end < len(flattened) else "")


def _read_registered_note(
    notes_dir: Path,
    row: dict[str, Any],
) -> tuple[str, int] | None:
    slug = row.get("slug")
    raw_path = row.get("file_path")
    if (
        not isinstance(slug, str)
        or not slug
        or Path(slug).name != slug
        or slug in {".", ".."}
        or not isinstance(raw_path, str)
    ):
        return None
    try:
        if notes_dir.is_symlink():
            return None
        root = notes_dir.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if Path(raw_path) != root / f"{slug}.md":
        return None

    root_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    root_flags |= getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    file_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
    file_flags |= getattr(os, "O_NOFOLLOW", 0)
    try:
        root_descriptor = os.open(root, root_flags)
    except OSError:
        return None
    try:
        if not stat.S_ISDIR(os.fstat(root_descriptor).st_mode):
            return None
        try:
            descriptor = os.open(f"{slug}.md", file_flags, dir_fd=root_descriptor)
        except OSError:
            return None
        try:
            file_stat = os.fstat(descriptor)
            if (
                not stat.S_ISREG(file_stat.st_mode)
                or file_stat.st_nlink != 1
                or file_stat.st_size < 0
                or file_stat.st_size > MAX_REGISTERED_FILE_BYTES
            ):
                return None
            raw = os.read(descriptor, MAX_REGISTERED_FILE_BYTES + 1)
            if len(raw) > MAX_REGISTERED_FILE_BYTES or b"\x00" in raw:
                return None
            try:
                return raw.decode("utf-8"), len(raw)
            except UnicodeDecodeError:
                return None
        finally:
            os.close(descriptor)
    finally:
        os.close(root_descriptor)


class LiteralKnowledgeSearch:
    """Search registered local data plus the existing allowlisted file scanner."""

    def __init__(
        self,
        store: DataStore,
        *,
        notes_dir: Path,
        allowed_roots: list[Path],
        file_search: FileLiteralSearch | None = None,
    ) -> None:
        self._store = store
        self._notes_dir = Path(notes_dir)
        self._allowed_roots = resolve_allowed_roots(allowed_roots)
        self._file_search = file_search or SearchLocalFilesTool(list(self._allowed_roots))

    async def search(
        self,
        query: str,
        *,
        max_results: int,
    ) -> tuple[list[KnowledgeSearchItem], bool]:
        registered_items, registered_truncated = await asyncio.to_thread(
            self._search_registered_sources,
            query,
        )
        file_result = await self._file_search.execute(
            query=query,
            path=".",
            root_index=0,
            case_sensitive=False,
            max_results=max_results,
        )
        if not file_result.success:
            raise RuntimeError("bounded local file search failed")
        file_items = self._file_items(file_result.output)
        all_items = registered_items + file_items
        return all_items[:max_results], (
            registered_truncated or file_result.truncated or len(all_items) > max_results
        )

    def _search_registered_sources(
        self,
        query: str,
    ) -> tuple[list[KnowledgeSearchItem], bool]:
        normalized_query = query.casefold()
        items: list[KnowledgeSearchItem] = []
        files_read = 0
        bytes_read = 0
        truncated = False

        research_service = ResearchLibraryService(self._store, self._notes_dir)
        research_page = research_service.list(
            query="",
            limit=MAX_RESEARCH_PAGE_SIZE,
            offset=0,
        )
        research_ids = {
            int(item["id"]) for item in research_page["items"] if type(item.get("id")) is int
        }
        if research_page["has_more"]:
            truncated = True

        all_note_rows = self._store.list_notes()
        rows = all_note_rows[:MAX_REGISTERED_ROWS_SCANNED]
        if len(all_note_rows) > MAX_REGISTERED_ROWS_SCANNED:
            truncated = True
        row_by_id = {int(row["id"]): row for row in rows if type(row.get("id")) is int}

        for note_id in sorted(research_ids):
            if files_read >= MAX_REGISTERED_FILES_READ:
                truncated = True
                break
            detail = research_service.get(note_id)
            if detail is None:
                continue
            content = str(detail.get("content", ""))
            consumed = len(content.encode("utf-8"))
            if bytes_read + consumed > MAX_REGISTERED_TOTAL_BYTES:
                truncated = True
                break
            files_read += 1
            bytes_read += consumed
            searchable = " ".join(
                [
                    str(detail.get("title", "")),
                    *[str(tag) for tag in detail.get("tags", [])],
                    content,
                ]
            )
            if normalized_query not in searchable.casefold():
                continue
            items.append(
                KnowledgeSearchItem(
                    source=KnowledgeSource.AGENT_RESEARCH_NOTE,
                    source_label=knowledge_source_label(KnowledgeSource.AGENT_RESEARCH_NOTE),
                    match_type=KnowledgeMatchType.LITERAL,
                    title=clean_knowledge_text(
                        detail.get("title"),
                        limit=MAX_KNOWLEDGE_TITLE_CHARS,
                    ),
                    excerpt=_literal_excerpt(searchable, normalized_query),
                    reference=f"research_note:{note_id}",
                )
            )

        for note_id, row in sorted(row_by_id.items()):
            if note_id in research_ids:
                continue
            if files_read >= MAX_REGISTERED_FILES_READ:
                truncated = True
                break
            read_result = _read_registered_note(self._notes_dir, row)
            if read_result is None:
                continue
            content, consumed = read_result
            if bytes_read + consumed > MAX_REGISTERED_TOTAL_BYTES:
                truncated = True
                break
            files_read += 1
            bytes_read += consumed
            searchable = " ".join(
                [
                    str(row.get("title", "")),
                    str(row.get("tags", "")),
                    content,
                ]
            )
            if normalized_query not in searchable.casefold():
                continue
            items.append(
                KnowledgeSearchItem(
                    source=KnowledgeSource.NOTE,
                    source_label=knowledge_source_label(KnowledgeSource.NOTE),
                    match_type=KnowledgeMatchType.LITERAL,
                    title=clean_knowledge_text(
                        row.get("title"),
                        limit=MAX_KNOWLEDGE_TITLE_CHARS,
                    ),
                    excerpt=_literal_excerpt(searchable, normalized_query),
                    reference=f"note:{note_id}",
                )
            )

        memories = self._store.get_all_memories()
        if len(memories) > MAX_REGISTERED_ROWS_SCANNED:
            truncated = True
        for row in memories[:MAX_REGISTERED_ROWS_SCANNED]:
            memory_id = row.get("id")
            memory_content = row.get("content")
            category = row.get("category")
            if type(memory_id) is not int or not isinstance(memory_content, str):
                continue
            searchable = f"{category or ''} {memory_content}"
            if normalized_query not in searchable.casefold():
                continue
            items.append(
                KnowledgeSearchItem(
                    source=KnowledgeSource.LONG_TERM_MEMORY,
                    source_label=knowledge_source_label(KnowledgeSource.LONG_TERM_MEMORY),
                    match_type=KnowledgeMatchType.LITERAL,
                    title=clean_knowledge_text(
                        category or "general",
                        limit=MAX_KNOWLEDGE_TITLE_CHARS,
                    ),
                    excerpt=_literal_excerpt(searchable, normalized_query),
                    reference=f"memory:{memory_id}",
                )
            )
        return items, truncated

    def _file_items(self, output: str) -> list[KnowledgeSearchItem]:
        items: list[KnowledgeSearchItem] = []
        notes_root = self._notes_dir.resolve()
        for line in output.splitlines():
            try:
                value = json.loads(line)
            except (TypeError, ValueError):
                continue
            if not isinstance(value, dict) or "meta" in value:
                continue
            read_args = value.get("read_file_args")
            match_text = value.get("match_text")
            if not isinstance(read_args, dict) or not isinstance(match_text, str):
                continue
            root_index = read_args.get("root_index")
            relative_path = read_args.get("path")
            if (
                type(root_index) is not int
                or not 1 <= root_index <= len(self._allowed_roots)
                or not isinstance(relative_path, str)
            ):
                continue
            try:
                candidate = (self._allowed_roots[root_index - 1] / relative_path).resolve()
            except (OSError, RuntimeError):
                continue
            if is_within(candidate, (notes_root,)):
                continue
            match = _FILE_MATCH.fullmatch(match_text)
            if match is None or int(match.group("root")) != root_index:
                continue
            items.append(
                KnowledgeSearchItem(
                    source=KnowledgeSource.ALLOWED_FILE,
                    source_label=knowledge_source_label(KnowledgeSource.ALLOWED_FILE),
                    match_type=KnowledgeMatchType.LITERAL,
                    title=clean_knowledge_text(
                        relative_path,
                        limit=MAX_KNOWLEDGE_TITLE_CHARS,
                    ),
                    excerpt=clean_knowledge_text(
                        match.group("excerpt"),
                        limit=MAX_KNOWLEDGE_EXCERPT_CHARS,
                    ),
                    reference=(f"root[{root_index}]/{relative_path}:{match.group('line')}"),
                )
            )
        return items


__all__ = ["FileLiteralSearch", "LiteralKnowledgeSearch"]
