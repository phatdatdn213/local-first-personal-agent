"""Read-only contracts for the Agent-managed research library."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.memory.store import DataStore
from src.services.notes import NotesService
from src.services.obsidian import ObsidianResearchService
from src.services.research_library import ResearchLibraryService


def _store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path / "data")
    store.initialize()
    return store


def _research(store: DataStore, notes_dir: Path) -> int:
    ObsidianResearchService(store, notes_dir).save(
        title="Nghiên cứu Agent",
        content="Nội dung công khai đã tổng hợp.",
        sources=["https://example.com/source"],
        tags=["ai"],
    )
    return int(store.list_notes()[0]["id"])


def test_library_lists_only_agent_managed_research_and_returns_safe_detail(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    notes_dir = tmp_path / "notes"
    NotesService(store, notes_dir).create("Ý tưởng riêng", "Không phải research")
    research_id = _research(store, notes_dir)
    unmanaged = notes_dir / "research-deadbeefdeadbeefdeadbeefdeadbeef.md"
    unmanaged.write_text("không đăng ký", encoding="utf-8")

    library = ResearchLibraryService(store, notes_dir)
    page = library.list(query="AI", limit=10)

    assert page["has_more"] is False
    assert page["items"] == [
        {
            "id": research_id,
            "title": "Nghiên cứu Agent",
            "tags": ["research", "ai"],
            "created_at": page["items"][0]["created_at"],
            "updated_at": page["items"][0]["updated_at"],
        }
    ]
    assert "file_path" not in page["items"][0]
    assert "slug" not in page["items"][0]

    detail = library.get(research_id)
    assert detail is not None
    assert detail["content"] == "Nội dung công khai đã tổng hợp."
    assert detail["sources"] == ["https://example.com/source"]
    assert "file_path" not in detail
    assert "slug" not in detail


def test_library_search_is_bounded_and_paginates_after_safe_filtering(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    notes_dir = tmp_path / "notes"
    for index in range(3):
        ObsidianResearchService(store, notes_dir).save(
            title=f"Chủ đề {index}",
            content=f"Nội dung {index}",
            tags=["agent"],
        )
    library = ResearchLibraryService(store, notes_dir)

    first = library.list(query="agent", limit=2, offset=0)
    second = library.list(query="agent", limit=2, offset=2)

    assert len(first["items"]) == 2
    assert first["has_more"] is True
    assert len(second["items"]) == 1
    assert second["has_more"] is False
    with pytest.raises(ValueError):
        library.list(query="x" * 161)


def test_library_rejects_symlink_hardlink_oversize_and_invalid_utf8(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path)
    notes_dir = tmp_path / "notes"
    research_id = _research(store, notes_dir)
    row = store.get_note_by_id(research_id)
    assert row is not None
    path = Path(row["file_path"])
    original = path.read_bytes()
    library = ResearchLibraryService(store, notes_dir)

    path.unlink()
    outside = tmp_path / "outside.md"
    outside.write_bytes(original)
    path.symlink_to(outside)
    assert library.get(research_id) is None

    path.unlink()
    os.link(outside, path)
    assert library.get(research_id) is None

    path.unlink()
    path.write_bytes(b"x" * (64 * 1024 + 1))
    assert library.get(research_id) is None

    path.write_bytes(b"\xff\xfe")
    assert library.get(research_id) is None


def test_library_rejects_symlink_root_and_tampered_metadata_path(tmp_path: Path) -> None:
    store = _store(tmp_path)
    real_notes = tmp_path / "real-notes"
    research_id = _research(store, real_notes)

    linked_notes = tmp_path / "linked-notes"
    linked_notes.symlink_to(real_notes, target_is_directory=True)
    assert ResearchLibraryService(store, linked_notes).get(research_id) is None

    with store.connect() as conn:
        conn.execute(
            "UPDATE notes SET file_path = ? WHERE id = ?",
            (str(tmp_path / "outside.md"), research_id),
        )
    library = ResearchLibraryService(store, real_notes)
    assert library.list()["items"] == []
    assert library.get(research_id) is None
