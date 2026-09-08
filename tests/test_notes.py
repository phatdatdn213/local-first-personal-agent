"""Tests for notes service."""

import os
import tempfile
from pathlib import Path

import pytest

from src.core.approval import PolicyOutcome, RiskLevel, ToolExecutionPolicy
from src.core.todo_request import MAX_SQLITE_ROWID
from src.memory.store import DataStore
from src.services.notes import NotesService
from src.tools.builtin.note_tools import DeleteNoteTool


def test_notes_crud():
    with tempfile.TemporaryDirectory() as tmp:
        store = DataStore(Path(tmp))
        store.initialize()
        notes_dir = Path(tmp) / "notes"
        svc = NotesService(store, notes_dir)

        created = svc.create("Họp team", content="# Agenda\n- Update", tags=["work"])
        assert created["slug"] == "họp-team" or created["slug"].startswith("họp-team")

        note = svc.get(created["slug"])
        assert note is not None
        assert "Agenda" in note["content"]

        results = svc.search("Họp")
        assert len(results) >= 1

        assert svc.update(created["slug"], content="Updated content")
        updated = svc.get(created["slug"])
        assert updated is not None
        assert "Updated" in updated["content"]


def test_notes_reject_metadata_path_outside_vault(tmp_path: Path):
    store = DataStore(tmp_path / "data")
    store.initialize()
    notes_dir = tmp_path / "notes"
    service = NotesService(store, notes_dir)
    outside = tmp_path / "outside.md"
    outside.write_text("customer secret", encoding="utf-8")
    store.insert_note("tampered", "tampered", str(outside))

    assert service.get("tampered") is None
    assert not service.update("tampered", content="overwrite")
    assert outside.read_text(encoding="utf-8") == "customer secret"

    with pytest.raises(ValueError, match="không an toàn"):
        service.delete(1)
    assert outside.read_text(encoding="utf-8") == "customer secret"
    assert store.get_note_by_id(1) is not None


def test_note_delete_removes_managed_file_and_metadata(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "data")
    store.initialize()
    service = NotesService(store, tmp_path / "notes")
    created = service.create("Ý tưởng local", content="Nội dung riêng tư")
    path = Path(created["file_path"])

    assert service.delete(created["id"]) is True
    assert service.delete(created["id"]) is False
    assert path.exists() is False
    assert store.get_note_by_id(created["id"]) is None
    assert list(path.parent.glob(f".{path.name}.*.deleting")) == []


def test_note_delete_rolls_file_back_when_metadata_delete_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = DataStore(tmp_path / "data")
    store.initialize()
    service = NotesService(store, tmp_path / "notes")
    created = service.create("Rollback", content="Phải còn nguyên")
    path = Path(created["file_path"])

    def fail_delete(note_id: int) -> bool:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(store, "delete_note", fail_delete)

    with pytest.raises(RuntimeError, match="metadata"):
        service.delete(created["id"])

    restored = path.read_text(encoding="utf-8")
    assert restored.startswith("---\ntype: note\nsource: manual\n")
    assert restored.endswith("Phải còn nguyên\n")
    assert store.get_note_by_id(created["id"]) is not None
    assert list(path.parent.glob(f".{path.name}.*.deleting")) == []


def test_note_delete_rejects_symlink_and_hardlink(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "data")
    store.initialize()
    notes_dir = tmp_path / "notes"
    service = NotesService(store, notes_dir)

    target = notes_dir / "target.md"
    target.write_text("target", encoding="utf-8")
    symlink = notes_dir / "linked.md"
    symlink.symlink_to(target)
    symlink_id = store.insert_note("symlink", "symlink", str(symlink))

    with pytest.raises(ValueError, match="symbolic link"):
        service.delete(symlink_id)
    assert symlink.is_symlink()
    assert target.read_text(encoding="utf-8") == "target"
    assert store.get_note_by_id(symlink_id) is not None

    original = notes_dir / "original.md"
    hardlink = notes_dir / "hardlink.md"
    original.write_text("shared", encoding="utf-8")
    os.link(original, hardlink)
    hardlink_id = store.insert_note("hardlink", "hardlink", str(hardlink))

    with pytest.raises(ValueError, match="hard link"):
        service.delete(hardlink_id)
    assert original.read_text(encoding="utf-8") == "shared"
    assert hardlink.exists()
    assert store.get_note_by_id(hardlink_id) is not None


@pytest.mark.asyncio
async def test_delete_note_tool_is_exact_destructive_and_local(tmp_path: Path) -> None:
    store = DataStore(tmp_path / "data")
    store.initialize()
    service = NotesService(store, tmp_path / "notes")
    created = service.create("Xóa qua tool")
    tool = DeleteNoteTool(service)

    decision = ToolExecutionPolicy().evaluate(tool, {"note_id": created["id"]})

    assert tool.risk_level is RiskLevel.DESTRUCTIVE
    assert tool.approval_scope({"note_id": created["id"]}) == (f"note:{created['id']}:delete")
    assert decision.outcome is PolicyOutcome.REQUIRE_APPROVAL
    assert decision.allow_always is False
    assert (await tool.execute(note_id=created["id"])).success is True
    assert (await tool.execute(note_id=created["id"])).success is False

    invalid = await tool.execute(note_id=MAX_SQLITE_ROWID + 1)
    assert invalid.success is False
    assert invalid.error == "note_id không hợp lệ"
