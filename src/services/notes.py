"""Notes service — markdown vault local."""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import uuid
from pathlib import Path
from typing import Any

from src.memory.store import DataStore

logger = logging.getLogger(__name__)
MAX_MANAGED_NOTE_READ_BYTES = 128 * 1024
MAX_REMOTE_NOTES_PER_PAGE = 50
MAX_REMOTE_NOTES_OFFSET = 10_000
MAX_NOTE_SLUG_CHARS = 120


def _slugify(title: str) -> str:
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug, flags=re.UNICODE)
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug[:80] or "note"


class NotesService:
    def __init__(self, store: DataStore, notes_dir: Path) -> None:
        self._store = store
        self._notes_dir = notes_dir
        self._notes_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self._notes_dir, 0o700)
        except OSError:
            pass

    def _safe_note_path(self, raw_path: str, strict: bool = False) -> Path | None:
        try:
            path = Path(raw_path).resolve(strict=strict)
            root = self._notes_dir.resolve()
        except (OSError, RuntimeError):
            return None
        if not path.is_relative_to(root):
            return None
        return path

    def _managed_delete_path(self, raw_path: str) -> Path | None:
        """Resolve the parent, but never follow the final path component."""
        raw = Path(raw_path)
        if not raw.name or raw.name in {".", ".."}:
            return None
        try:
            root = self._notes_dir.resolve(strict=True)
            parent = raw.parent.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        path = parent / raw.name
        if not path.is_relative_to(root):
            return None
        return path

    def _read_managed_text(self, raw_path: str) -> str | None:
        """Read one managed regular file without following its final link."""

        path = self._managed_delete_path(raw_path)
        if path is None:
            return None
        flags = os.O_RDONLY
        flags |= getattr(os, "O_CLOEXEC", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except OSError:
            return None
        try:
            file_stat = os.fstat(descriptor)
            if (
                not stat.S_ISREG(file_stat.st_mode)
                or file_stat.st_nlink != 1
                or file_stat.st_size > MAX_MANAGED_NOTE_READ_BYTES
            ):
                return None
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(descriptor, min(16_384, MAX_MANAGED_NOTE_READ_BYTES + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > MAX_MANAGED_NOTE_READ_BYTES:
                    return None
            try:
                return b"".join(chunks).decode("utf-8")
            except UnicodeDecodeError:
                return None
        finally:
            os.close(descriptor)

    @staticmethod
    def _restore_deleted_file(tombstone: Path, destination: Path) -> None:
        if destination.exists() or destination.is_symlink():
            raise RuntimeError("Không thể rollback file ghi chú một cách an toàn.")
        tombstone.rename(destination)

    def create(
        self,
        title: str,
        content: str = "",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        slug = _slugify(title)
        base_slug = slug
        counter = 1
        while True:
            if self._store.get_note_by_slug(slug):
                slug = f"{base_slug}-{counter}"
                counter += 1
                continue
            file_path = self._notes_dir / f"{slug}.md"
            try:
                with file_path.open("x", encoding="utf-8") as handle:
                    handle.write(content)
                break
            except FileExistsError:
                slug = f"{base_slug}-{counter}"
                counter += 1
        try:
            os.chmod(file_path, 0o600)
        except OSError:
            pass
        try:
            note_id = self._store.insert_note(title, slug, str(file_path), tags)
        except Exception:
            try:
                file_path.unlink()
            except OSError:
                pass
            raise
        return {"id": note_id, "slug": slug, "title": title, "file_path": str(file_path)}

    def create_from_inbox(
        self,
        item_id: int,
        *,
        inbox_content: str,
        title: str,
        tags: list[str],
    ) -> int | None:
        """Create a managed file plus one atomic SQLite conversion unit.

        The file is published first and removed if the database transaction
        cannot commit, so ordinary failures leave neither an orphan file nor
        partial note/conversion rows.
        """

        slug = _slugify(title)
        base_slug = slug
        counter = 1
        while True:
            if self._store.get_note_by_slug(slug):
                slug = f"{base_slug}-{counter}"
                counter += 1
                continue
            file_path = self._notes_dir / f"{slug}.md"
            try:
                with file_path.open("x", encoding="utf-8") as handle:
                    handle.write(inbox_content)
                    handle.flush()
                    os.fsync(handle.fileno())
                break
            except FileExistsError:
                slug = f"{base_slug}-{counter}"
                counter += 1
        try:
            os.chmod(file_path, 0o600)
        except OSError:
            pass
        try:
            note_id = self._store.convert_inbox_to_note(
                item_id,
                content=inbox_content,
                title=title,
                slug=slug,
                file_path=str(file_path),
                tags=tags,
            )
        except Exception:
            try:
                file_path.unlink()
            except OSError as cleanup_error:
                raise RuntimeError("inbox_note_file_rollback_failed") from cleanup_error
            raise
        if note_id is None:
            try:
                file_path.unlink()
            except OSError as cleanup_error:
                raise RuntimeError("inbox_note_file_rollback_failed") from cleanup_error
        return note_id

    def get(self, slug: str) -> dict[str, Any] | None:
        if (
            not isinstance(slug, str)
            or not 1 <= len(slug) <= MAX_NOTE_SLUG_CHARS
            or "/" in slug
            or "\\" in slug
            or slug in {".", ".."}
        ):
            return None
        meta = self._store.get_note_by_slug(slug)
        if not meta:
            return None
        content = self._read_managed_text(meta["file_path"])
        if content is None:
            return None
        return {**meta, "content": content, "tags": json.loads(meta.get("tags", "[]"))}

    def update(
        self,
        slug: str,
        title: str | None = None,
        content: str | None = None,
        tags: list[str] | None = None,
    ) -> bool:
        meta = self._store.get_note_by_slug(slug)
        if not meta:
            return False

        path = self._safe_note_path(meta["file_path"])
        if path is None:
            return False
        if content is not None:
            path.write_text(content, encoding="utf-8")

        if title or tags is not None:
            self._store.update_note_meta(meta["id"], title or meta["title"], tags)
        return True

    def list_all(self) -> list[dict[str, Any]]:
        notes = self._store.list_notes()
        for n in notes:
            n["tags"] = json.loads(n.get("tags", "[]"))
        return notes

    def list_page(self, *, limit: int = 25, offset: int = 0) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= MAX_REMOTE_NOTES_PER_PAGE:
            raise ValueError("notes_limit_invalid")
        if type(offset) is not int or not 0 <= offset <= MAX_REMOTE_NOTES_OFFSET:
            raise ValueError("notes_offset_invalid")
        notes = self._store.list_note_page(limit=limit, offset=offset)
        for note in notes:
            note["tags"] = json.loads(note.get("tags", "[]"))
        return notes

    def search(self, query: str) -> list[dict[str, Any]]:
        notes = self._store.search_notes(query)
        results = []
        for n in notes:
            item = {**n, "tags": json.loads(n.get("tags", "[]"))}
            content = self._read_managed_text(n["file_path"])
            if content is not None:
                item["snippet"] = content[:200]
            results.append(item)
        return results

    def delete(self, note_id: int) -> bool:
        """Delete one managed note with a reversible file-system staging step."""
        meta = self._store.get_note_by_id(note_id)
        if not meta:
            return False

        path = self._managed_delete_path(meta["file_path"])
        if path is None:
            raise ValueError("Đường dẫn file ghi chú không an toàn.")

        tombstone: Path | None = None
        try:
            file_stat = path.lstat()
        except FileNotFoundError:
            file_stat = None
        except OSError as error:
            raise RuntimeError("Không thể kiểm tra file ghi chú.") from error

        if file_stat is not None:
            if stat.S_ISLNK(file_stat.st_mode):
                raise ValueError("Không xóa ghi chú qua symbolic link.")
            if not stat.S_ISREG(file_stat.st_mode):
                raise ValueError("File ghi chú không phải file thường.")
            if file_stat.st_nlink != 1:
                raise ValueError("Không xóa ghi chú có hard link.")

            tombstone = path.with_name(f".{path.name}.{uuid.uuid4().hex}.deleting")
            try:
                path.rename(tombstone)
                staged_stat = tombstone.lstat()
                if not stat.S_ISREG(staged_stat.st_mode) or staged_stat.st_nlink != 1:
                    self._restore_deleted_file(tombstone, path)
                    raise ValueError("File ghi chú thay đổi trong lúc xóa.")
            except (OSError, RuntimeError) as error:
                if tombstone.exists() and not path.exists():
                    try:
                        self._restore_deleted_file(tombstone, path)
                    except (OSError, RuntimeError):
                        raise RuntimeError("Không thể rollback file ghi chú.") from error
                raise RuntimeError("Không thể chuẩn bị xóa file ghi chú.") from error

        try:
            deleted = self._store.delete_note(note_id)
        except Exception as error:
            if tombstone is not None:
                try:
                    self._restore_deleted_file(tombstone, path)
                except (OSError, RuntimeError) as rollback_error:
                    raise RuntimeError("Không thể rollback file ghi chú.") from rollback_error
            raise RuntimeError("Không thể xóa metadata ghi chú.") from error

        if not deleted:
            if tombstone is not None:
                try:
                    self._restore_deleted_file(tombstone, path)
                except (OSError, RuntimeError) as error:
                    raise RuntimeError("Không thể rollback file ghi chú.") from error
            return False

        if tombstone is not None:
            try:
                tombstone.unlink()
            except OSError:
                # The note is already absent from the managed index. Keep the
                # hidden tombstone instead of risking an unsafe DB recreation.
                logger.error("Deleted note #%s left a tombstone for manual cleanup", note_id)
        return True
