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

    def get(self, slug: str) -> dict[str, Any] | None:
        meta = self._store.get_note_by_slug(slug)
        if not meta:
            return None
        path = self._safe_note_path(meta["file_path"], strict=True)
        if path is None or not path.is_file():
            return None
        content = path.read_text(encoding="utf-8")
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

    def search(self, query: str) -> list[dict[str, Any]]:
        notes = self._store.search_notes(query)
        results = []
        for n in notes:
            item = {**n, "tags": json.loads(n.get("tags", "[]"))}
            path = self._safe_note_path(n["file_path"], strict=True)
            if path is not None and path.is_file():
                item["snippet"] = path.read_text(encoding="utf-8")[:200]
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
