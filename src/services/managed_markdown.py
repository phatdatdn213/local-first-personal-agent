"""Canonical managed-Markdown contract and read-only vault health scan."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.memory.store import DataStore

MAX_MANAGED_MARKDOWN_BYTES = 128 * 1024
MAX_VAULT_HEALTH_ITEMS = 200
MAX_MANAGED_TITLE_CHARS = 200
MAX_MANAGED_TAGS = 12
MAX_MANAGED_TAG_CHARS = 64
MANAGED_NOTE_SOURCES = frozenset({"manual", "inbox", "public_research", "specialist_result"})


class ManagedMarkdownError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _validate_metadata(*, title: object, tags: object, created_at: object) -> None:
    if (
        not isinstance(title, str)
        or not 1 <= len(title.strip()) <= MAX_MANAGED_TITLE_CHARS
        or any(ord(char) < 32 for char in title)
        or not isinstance(created_at, str)
        or not 1 <= len(created_at) <= 64
        or not isinstance(tags, list)
        or len(tags) > MAX_MANAGED_TAGS
        or any(
            not isinstance(tag, str)
            or not 1 <= len(tag.strip()) <= MAX_MANAGED_TAG_CHARS
            or any(ord(char) < 32 for char in tag)
            for tag in tags
        )
    ):
        raise ManagedMarkdownError("frontmatter_invalid")


def render_managed_markdown(
    *, title: str, body: str, source: str, created_at: str, tags: list[str]
) -> str:
    if source not in MANAGED_NOTE_SOURCES:
        raise ManagedMarkdownError("note_source_invalid")
    _validate_metadata(title=title, tags=tags, created_at=created_at)
    frontmatter = [
        "---",
        "type: note",
        f"source: {source}",
        f"created_at: {json.dumps(created_at, ensure_ascii=False)}",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"tags: {json.dumps(tags, ensure_ascii=False)}",
        "---",
        "",
        body.strip(),
    ]
    return "\n".join(frontmatter).rstrip() + "\n"


def parse_managed_frontmatter(text: str) -> dict[str, Any] | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ManagedMarkdownError("frontmatter_invalid")
    values: dict[str, Any] = {}
    for line in text[4:end].splitlines():
        key, separator, raw = line.partition(":")
        if not separator or key in values:
            raise ManagedMarkdownError("frontmatter_invalid")
        raw = raw.strip()
        if key in {"created_at", "title", "tags"}:
            try:
                values[key] = json.loads(raw)
            except (TypeError, ValueError) as error:
                raise ManagedMarkdownError("frontmatter_invalid") from error
        else:
            values[key] = raw
    if values.get("type") != "note" or values.get("source") not in MANAGED_NOTE_SOURCES:
        raise ManagedMarkdownError("frontmatter_invalid")
    _validate_metadata(
        title=values.get("title"),
        tags=values.get("tags"),
        created_at=values.get("created_at"),
    )
    values["body"] = text[end + 5 :]
    return values


def file_fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class VaultHealthReport:
    status: str
    managed_count: int
    healthy_count: int
    drift_count: int
    error_count: int
    orphan_count: int
    items: tuple[dict[str, Any], ...]

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "managed_count": self.managed_count,
            "healthy_count": self.healthy_count,
            "drift_count": self.drift_count,
            "error_count": self.error_count,
            "orphan_count": self.orphan_count,
            "items": list(self.items[:MAX_VAULT_HEALTH_ITEMS]),
        }


class VaultHealthScanner:
    """Inspect registered files without repairing, adopting or mutating anything."""

    def __init__(self, store: DataStore, notes_dir: Path) -> None:
        self._store = store
        self._notes_dir = Path(notes_dir)

    @staticmethod
    def _read(path: Path) -> tuple[bytes, os.stat_result]:
        flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ManagedMarkdownError("note_topology_invalid")
            if info.st_size > MAX_MANAGED_MARKDOWN_BYTES:
                raise ManagedMarkdownError("note_size_invalid")
            chunks: list[bytes] = []
            remaining = info.st_size
            while remaining:
                chunk = os.read(descriptor, min(remaining, 64 * 1024))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            data = b"".join(chunks)
            if len(data) != info.st_size:
                raise ManagedMarkdownError("note_read_invalid")
            data.decode("utf-8")
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise ManagedMarkdownError("note_permission_invalid")
            return data, info
        except UnicodeDecodeError as error:
            raise ManagedMarkdownError("note_encoding_invalid") from error
        finally:
            os.close(descriptor)

    def scan(self) -> VaultHealthReport:
        rows = self._store.list_notes()
        items: list[dict[str, Any]] = []
        registered: set[Path] = set()
        if not rows and not self._notes_dir.exists() and not self._notes_dir.is_symlink():
            return VaultHealthReport("healthy", 0, 0, 0, 0, 0, ())
        try:
            if self._notes_dir.is_symlink():
                raise OSError
            root = self._notes_dir.resolve(strict=True)
            if stat.S_IMODE(root.stat().st_mode) & 0o077:
                raise OSError
        except OSError:
            return VaultHealthReport("error", len(rows), 0, 0, len(rows) or 1, 0, ())
        healthy = drift = errors = 0
        for row in rows:
            code = "healthy"
            fingerprint: str | None = None
            candidate_title: str | None = None
            candidate_tags: list[str] | None = None
            try:
                raw = Path(row["file_path"])
                path = raw.parent.resolve(strict=True) / raw.name
                if not path.is_relative_to(root) or path.parent != root:
                    raise ManagedMarkdownError("note_path_invalid")
                data, _ = self._read(path)
                registered.add(path)
                fingerprint = file_fingerprint(data)
                frontmatter = parse_managed_frontmatter(data.decode("utf-8"))
                if frontmatter is not None:
                    stored_tags = json.loads(row.get("tags") or "[]")
                    if frontmatter["title"] != row["title"] or frontmatter["tags"] != stored_tags:
                        code = "metadata_review_required"
                        candidate_title = frontmatter["title"]
                        candidate_tags = frontmatter["tags"]
                        drift += 1
                    else:
                        healthy += 1
                else:
                    healthy += 1
            except (OSError, RuntimeError, TypeError, ValueError, ManagedMarkdownError) as error:
                code = error.code if isinstance(error, ManagedMarkdownError) else "note_unavailable"
                errors += 1
            items.append(
                {
                    "slug": row["slug"],
                    "status": code,
                    "fingerprint": fingerprint,
                    "candidate_title": candidate_title,
                    "candidate_tags": candidate_tags,
                }
            )
        orphan_count = 0
        try:
            for path in root.glob("*.md"):
                if path in registered or path.is_symlink():
                    continue
                try:
                    data, _ = self._read(path)
                    if parse_managed_frontmatter(data.decode("utf-8")) is not None:
                        orphan_count += 1
                except (OSError, ValueError):
                    continue
        except OSError:
            errors += 1
        status = "error" if errors else ("review_required" if drift or orphan_count else "healthy")
        return VaultHealthReport(
            status, len(rows), healthy, drift, errors, orphan_count, tuple(items)
        )
