from __future__ import annotations

import os
from pathlib import Path

import pytest

from src.memory.store import DataStore
from src.services.managed_markdown import VaultHealthScanner, parse_managed_frontmatter
from src.services.notes import NotesService
from src.services.remote_knowledge_storage import (
    RemoteKnowledgeStorageError,
    RemoteKnowledgeStorageService,
)


def _store(tmp_path: Path) -> tuple[DataStore, NotesService, Path]:
    store = DataStore(tmp_path / "data")
    store.initialize()
    notes_dir = tmp_path / "notes"
    return store, NotesService(store, notes_dir), notes_dir


def test_new_notes_use_canonical_frontmatter_and_legacy_stays_readable(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    created = notes.create("Manual", "Body", ["one"])
    text = (notes_dir / f"{created['slug']}.md").read_text()
    metadata = parse_managed_frontmatter(text)
    assert metadata is not None
    assert metadata["type"] == "note"
    assert metadata["source"] == "manual"
    assert metadata["title"] == "Manual"
    assert metadata["tags"] == ["one"]

    legacy = notes_dir / "legacy.md"
    legacy.write_text("Legacy body", encoding="utf-8")
    os.chmod(legacy, 0o600)
    store.insert_note("Legacy", "legacy", str(legacy), [])
    assert notes.get("legacy")["content"] == "Legacy body"


def test_vault_health_detects_drift_orphan_and_unsafe_topology(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    created = notes.create("Stable", "Body", ["one"])
    scanner = VaultHealthScanner(store, notes_dir)
    assert scanner.scan().status == "healthy"

    path = notes_dir / f"{created['slug']}.md"
    path.write_text(path.read_text().replace('title: "Stable"', 'title: "Changed"'))
    assert scanner.scan().status == "review_required"
    assert scanner.scan().drift_count == 1

    orphan = notes_dir / "orphan.md"
    orphan.write_text(path.read_text(), encoding="utf-8")
    os.chmod(orphan, 0o600)
    assert scanner.scan().orphan_count == 1

    path.unlink()
    path.symlink_to(orphan)
    report = scanner.scan()
    assert report.status == "error"
    assert report.error_count == 1


class _Bridge:
    def __init__(self) -> None:
        self.result = {"schema_version": "email_draft_result.v1", "subject": "Hi", "body": "Body"}

    async def get(self, execution_id: str):
        return {
            "execution_id": execution_id,
            "workflow": "email_draft",
            "state": "completed",
            "result": self.result,
        }


@pytest.mark.asyncio
async def test_specialist_save_is_previewed_atomic_and_one_time(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    bridge = _Bridge()
    service = RemoteKnowledgeStorageService(notes, VaultHealthScanner(store, notes_dir), bridge.get)
    execution_id = "a" * 32
    session_id, preview = await service.stage_specialist(execution_id, session_id=None)
    action_id = preview.pending_approvals[0]["id"]
    assert store.list_notes() == []
    await service.approve(session_id=session_id, action_id=action_id, always_allow=False)
    assert len(store.list_notes()) == 1
    assert (notes_dir / f"specialist-{execution_id}.md").exists()
    with pytest.raises(
        RemoteKnowledgeStorageError, match="knowledge_receipt_consumed|knowledge_approval_not_found"
    ):
        await service.approve(session_id=session_id, action_id=action_id, always_allow=False)


@pytest.mark.asyncio
async def test_specialist_reject_and_stale_result_do_not_write(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    bridge = _Bridge()
    service = RemoteKnowledgeStorageService(notes, VaultHealthScanner(store, notes_dir), bridge.get)
    session_id, preview = await service.stage_specialist("b" * 32, session_id=None)
    service.reject(session_id=session_id, action_id=preview.pending_approvals[0]["id"])
    assert store.list_notes() == []

    session_id, preview = await service.stage_specialist("c" * 32, session_id=None)
    bridge.result = {**bridge.result, "body": "Changed"}
    with pytest.raises(RemoteKnowledgeStorageError, match="specialist_result_stale"):
        await service.approve(
            session_id=session_id,
            action_id=preview.pending_approvals[0]["id"],
            always_allow=False,
        )
    assert store.list_notes() == []


@pytest.mark.asyncio
async def test_metadata_review_requires_exact_fingerprint_and_approval(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    created = notes.create("Original", "Body", ["old"])
    path = notes_dir / f"{created['slug']}.md"
    path.write_text(
        path.read_text(encoding="utf-8")
        .replace('title: "Original"', 'title: "From Obsidian"')
        .replace('tags: ["old"]', 'tags: ["reviewed"]'),
        encoding="utf-8",
    )
    bridge = _Bridge()
    scanner = VaultHealthScanner(store, notes_dir)
    service = RemoteKnowledgeStorageService(notes, scanner, bridge.get)
    item = scanner.scan().items[0]

    session_id, preview = service.stage_metadata_review(
        slug=created["slug"],
        fingerprint=item["fingerprint"],
        session_id="unrelated-dashboard-session",
    )
    assert session_id.startswith("remote-knowledge-session-")
    assert store.get_note_by_slug(created["slug"])["title"] == "Original"
    service.reject(session_id=session_id, action_id=preview.pending_approvals[0]["id"])
    assert store.get_note_by_slug(created["slug"])["title"] == "Original"

    session_id, preview = service.stage_metadata_review(
        slug=created["slug"], fingerprint=item["fingerprint"], session_id=None
    )
    await service.approve(
        session_id=session_id,
        action_id=preview.pending_approvals[0]["id"],
        always_allow=False,
    )
    stored = store.get_note_by_slug(created["slug"])
    assert stored["title"] == "From Obsidian"
    assert stored["tags"] == '["reviewed"]'
    assert scanner.scan().status == "healthy"


@pytest.mark.asyncio
async def test_metadata_stale_revision_and_always_allow_fail_closed(tmp_path: Path) -> None:
    store, notes, notes_dir = _store(tmp_path)
    created = notes.create("Original", "Body", [])
    path = notes_dir / f"{created['slug']}.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace('title: "Original"', 'title: "Changed"'),
        encoding="utf-8",
    )
    scanner = VaultHealthScanner(store, notes_dir)
    service = RemoteKnowledgeStorageService(notes, scanner, _Bridge().get)
    item = scanner.scan().items[0]
    session_id, preview = service.stage_metadata_review(
        slug=created["slug"], fingerprint=item["fingerprint"], session_id=None
    )
    action_id = preview.pending_approvals[0]["id"]
    with pytest.raises(RemoteKnowledgeStorageError, match="remote_always_allow_denied"):
        await service.approve(session_id=session_id, action_id=action_id, always_allow=True)
    path.write_text(path.read_text(encoding="utf-8") + "new revision\n", encoding="utf-8")
    with pytest.raises(RemoteKnowledgeStorageError, match="note_revision_stale"):
        await service.approve(session_id=session_id, action_id=action_id, always_allow=False)
    assert store.get_note_by_slug(created["slug"])["title"] == "Original"


def test_specialist_database_failure_rolls_back_new_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, notes, notes_dir = _store(tmp_path)

    def fail_insert(*args: object, **kwargs: object) -> int:
        raise RuntimeError("synthetic database failure")

    monkeypatch.setattr(store, "insert_note", fail_insert)
    with pytest.raises(RuntimeError, match="synthetic database failure"):
        notes.create_specialist_result(
            execution_id="d" * 32,
            title="Validated result",
            content="Body",
            tags=["specialist"],
        )
    assert not (notes_dir / f"specialist-{'d' * 32}.md").exists()
    assert store.list_notes() == []
