"""Write-only capture of public research into an Obsidian-compatible vault."""

from __future__ import annotations

import json
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from src.memory.store import DataStore

MAX_RESEARCH_TITLE_CHARS = 200
MAX_RESEARCH_CONTENT_CHARS = 24_000
MAX_RESEARCH_CONTENT_BYTES = 48_000
MAX_RESEARCH_SOURCES = 20
MAX_RESEARCH_SOURCE_CHARS = 2_048
MAX_RESEARCH_TAGS = 12
MAX_RESEARCH_TAG_CHARS = 64
_BIDI_CONTROL_CODEPOINTS = {
    0x061C,
    0x200E,
    0x200F,
    *range(0x202A, 0x202F),
    *range(0x2066, 0x206A),
}


class ObsidianResearchError(ValueError):
    """A bounded validation/storage error that contains no vault details."""


def _contains_disallowed_control(value: str, *, allow_newlines: bool) -> bool:
    allowed = {"\n", "\t"} if allow_newlines else set()
    return any(
        character not in allowed
        and (
            ord(character) < 32
            or ord(character) == 127
            or ord(character) in _BIDI_CONTROL_CODEPOINTS
            or unicodedata.category(character) in {"Cc", "Zl", "Zp"}
        )
        for character in value
    )


def _normalize_title(value: str) -> str:
    if not isinstance(value, str):
        raise ObsidianResearchError("Tiêu đề nghiên cứu không hợp lệ.")
    title = value.strip()
    if (
        not title
        or len(title) > MAX_RESEARCH_TITLE_CHARS
        or _contains_disallowed_control(title, allow_newlines=False)
        or "\n" in title
        or "\r" in title
    ):
        raise ObsidianResearchError("Tiêu đề nghiên cứu không hợp lệ.")
    return title


def _normalize_content(value: str) -> str:
    if not isinstance(value, str):
        raise ObsidianResearchError("Nội dung nghiên cứu không hợp lệ.")
    content = value.strip()
    if (
        not content
        or len(content) > MAX_RESEARCH_CONTENT_CHARS
        or len(content.encode("utf-8")) > MAX_RESEARCH_CONTENT_BYTES
        or _contains_disallowed_control(content, allow_newlines=True)
        or "\r" in content
    ):
        raise ObsidianResearchError("Nội dung nghiên cứu không hợp lệ.")
    return content


def _normalize_tag(value: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) > MAX_RESEARCH_TAG_CHARS
        or _contains_disallowed_control(value, allow_newlines=False)
        or "\n" in value
        or "\r" in value
    ):
        raise ObsidianResearchError("Tag nghiên cứu không hợp lệ.")
    normalized = value.strip().lstrip("#")
    normalized = re.sub(r"\s+", "-", normalized)
    normalized = re.sub(r"[^\w/-]+", "-", normalized, flags=re.UNICODE)
    normalized = re.sub(r"-{2,}", "-", normalized).strip("-/")
    if not normalized or len(normalized) > MAX_RESEARCH_TAG_CHARS:
        raise ObsidianResearchError("Tag nghiên cứu không hợp lệ.")
    return normalized


def _normalize_tags(values: list[str] | None) -> list[str]:
    if values is None:
        values = []
    if not isinstance(values, list) or len(values) > MAX_RESEARCH_TAGS:
        raise ObsidianResearchError("Danh sách tag nghiên cứu không hợp lệ.")
    result = ["research"]
    seen = {"research"}
    for raw_value in values:
        value = _normalize_tag(raw_value)
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _normalize_source(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > MAX_RESEARCH_SOURCE_CHARS
        or _contains_disallowed_control(value, allow_newlines=False)
        or any(character.isspace() for character in value)
        or any(character in value for character in "<>")
    ):
        raise ObsidianResearchError("Nguồn nghiên cứu không hợp lệ.")
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
    except ValueError as error:
        raise ObsidianResearchError("Nguồn nghiên cứu không hợp lệ.") from error
    if (
        parsed.scheme.casefold() not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ObsidianResearchError("Nguồn nghiên cứu không hợp lệ.")
    return value


def _normalize_sources(values: list[str] | None) -> list[str]:
    if values is None:
        values = []
    if not isinstance(values, list) or len(values) > MAX_RESEARCH_SOURCES:
        raise ObsidianResearchError("Danh sách nguồn nghiên cứu không hợp lệ.")
    result: list[str] = []
    seen: set[str] = set()
    for raw_value in values:
        value = _normalize_source(raw_value)
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _render_markdown(
    *,
    title: str,
    content: str,
    tags: list[str],
    sources: list[str],
    created_at: str,
) -> str:
    frontmatter = [
        "---",
        "type: research",
        "source: public_research",
        f"created_at: {json.dumps(created_at, ensure_ascii=False)}",
        f"tags: {json.dumps(tags, ensure_ascii=False)}",
        f"sources: {json.dumps(sources, ensure_ascii=False)}",
        "---",
        "",
        f"# {title}",
        "",
        content,
    ]
    if sources:
        frontmatter.extend(("", "## Nguồn", ""))
        frontmatter.extend(f"- <{source}>" for source in sources)
    return "\n".join(frontmatter).rstrip() + "\n"


class ObsidianResearchService:
    """Create-only writer for Agent-managed Markdown notes.

    The service intentionally has no list/search/read/update method. SQLite
    records only the newly-created file so the existing backup/restore contract
    can include it.
    """

    def __init__(self, store: DataStore, notes_dir: Path) -> None:
        self._store = store
        self._notes_dir = Path(notes_dir)

    def _vault_root(self) -> Path:
        try:
            if self._notes_dir.is_symlink():
                raise ObsidianResearchError("Obsidian vault không hợp lệ.")
            self._notes_dir.mkdir(parents=True, exist_ok=True)
            if self._notes_dir.is_symlink() or not self._notes_dir.is_dir():
                raise ObsidianResearchError("Obsidian vault không hợp lệ.")
            root = self._notes_dir.resolve(strict=True)
            os.chmod(root, 0o700)
            return root
        except ObsidianResearchError:
            raise
        except OSError as error:
            raise ObsidianResearchError("Không thể chuẩn bị Obsidian vault.") from error

    def save(
        self,
        *,
        title: str,
        content: str,
        sources: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> None:
        safe_title = _normalize_title(title)
        safe_content = _normalize_content(content)
        safe_sources = _normalize_sources(sources)
        safe_tags = _normalize_tags(tags)
        created_at = datetime.now(timezone.utc).isoformat()
        markdown = _render_markdown(
            title=safe_title,
            content=safe_content,
            tags=safe_tags,
            sources=safe_sources,
            created_at=created_at,
        )
        root = self._vault_root()

        file_path: Path | None = None
        slug = ""
        for _ in range(3):
            slug = f"research-{uuid.uuid4().hex}"
            candidate = root / f"{slug}.md"
            created = False
            try:
                with candidate.open("x", encoding="utf-8", newline="\n") as handle:
                    created = True
                    handle.write(markdown)
                    handle.flush()
                    os.fsync(handle.fileno())
                file_path = candidate
                break
            except FileExistsError:
                continue
            except OSError as error:
                if created:
                    try:
                        candidate.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise ObsidianResearchError("Không thể tạo ghi chú nghiên cứu.") from error
        if file_path is None:
            raise ObsidianResearchError("Không thể tạo ghi chú nghiên cứu.")

        try:
            os.chmod(file_path, 0o600)
            self._store.insert_note(
                safe_title,
                slug,
                str(file_path),
                safe_tags,
            )
        except Exception as error:
            try:
                file_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise ObsidianResearchError("Không thể đăng ký ghi chú nghiên cứu.") from error


def research_note_schema() -> dict[str, Any]:
    """Shared strict schema for the model-facing capture tool."""

    return {
        "type": "object",
        "properties": {
            "title": {
                "type": "string",
                "description": "Tiêu đề ngắn của ghi chú nghiên cứu",
                "minLength": 1,
                "maxLength": MAX_RESEARCH_TITLE_CHARS,
            },
            "content": {
                "type": "string",
                "description": "Nội dung Markdown chỉ từ dữ liệu public trong phiên",
                "minLength": 1,
                "maxLength": MAX_RESEARCH_CONTENT_CHARS,
            },
            "sources": {
                "type": "array",
                "description": "Danh sách URL http/https công khai đã dùng",
                "items": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": MAX_RESEARCH_SOURCE_CHARS,
                },
                "maxItems": MAX_RESEARCH_SOURCES,
                "default": [],
            },
            "tags": {
                "type": "array",
                "description": "Tag Obsidian không có dấu cách; tag research được tự thêm",
                "items": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": MAX_RESEARCH_TAG_CHARS,
                },
                "maxItems": MAX_RESEARCH_TAGS,
                "default": [],
            },
        },
        "required": ["title", "content"],
        "additionalProperties": False,
    }
