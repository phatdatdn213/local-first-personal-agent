"""Tests for notes service."""

import tempfile
from pathlib import Path

from src.memory.store import DataStore
from src.services.notes import NotesService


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
