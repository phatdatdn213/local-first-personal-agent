"""Unit contracts for write-only public research capture into Obsidian."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import NoReturn

import pytest

from src.core.approval import RiskLevel
from src.core.execution import (
    ExecutionAuthorization,
    execution_arguments_fingerprint,
    execution_authorization,
)
from src.core.types import DataClassification, SessionMode
from src.memory.store import DataStore
from src.services import backup_archive as backup_archive_module
from src.services.backup import BackupService
from src.services.obsidian import ObsidianResearchError, ObsidianResearchService
from src.tools.builtin.obsidian_tools import SaveResearchNoteTool


def _initialized_store(tmp_path: Path) -> DataStore:
    store = DataStore(tmp_path / "data")
    store.initialize()
    return store


def _authorization(
    tool: SaveResearchNoteTool,
    arguments: dict[str, object],
    *,
    session_mode: SessionMode = SessionMode.PUBLIC_RESEARCH,
    classification: DataClassification = DataClassification.PUBLIC,
) -> ExecutionAuthorization:
    return ExecutionAuthorization(
        approval_id="approved-once",
        risk=RiskLevel.LOCAL_WRITE,
        origin="interactive",
        tool_name=tool.name,
        session_mode=session_mode,
        context_classification=classification,
        arguments_fingerprint=execution_arguments_fingerprint(tool.name, arguments),
    )


def test_research_service_creates_obsidian_markdown_and_registers_only_managed_file(
    tmp_path: Path,
) -> None:
    store = _initialized_store(tmp_path)
    notes_dir = tmp_path / "My Vault" / "TroLy Research"
    obsidian_config = notes_dir / ".obsidian" / "app.json"
    obsidian_config.parent.mkdir(parents=True)
    obsidian_config.write_text('{"showLineNumber":true}', encoding="utf-8")
    unmanaged = notes_dir / "manual.md"
    unmanaged.write_text("manual-note-must-survive", encoding="utf-8")
    service = ObsidianResearchService(store, notes_dir)

    result = service.save(
        title="Tổng hợp AI công khai",
        content="  Nội dung **Markdown**.\n\n- Ý chính  ",
        sources=[
            "https://example.com/report?q=ai",
            "https://example.com/report?q=ai",
        ],
        tags=["#AI Research", "research", "ai research"],
    )

    assert result is None
    managed_files = list(notes_dir.glob("research-*.md"))
    assert len(managed_files) == 1
    managed = managed_files[0]
    text = managed.read_text(encoding="utf-8")
    assert text.startswith("---\ntype: note\nsource: public_research\n")
    assert 'title: "Tổng hợp AI công khai"' in text
    assert 'tags: ["research", "AI-Research"]' in text
    assert "- <https://example.com/report?q=ai>" in text
    assert "# Tổng hợp AI công khai\n\nNội dung **Markdown**.\n\n- Ý chính" in text
    assert "## Nguồn\n\n- <https://example.com/report?q=ai>" in text
    assert text.endswith("\n")

    rows = store.list_notes()
    assert len(rows) == 1
    row = rows[0]
    assert row["title"] == "Tổng hợp AI công khai"
    assert row["slug"] == managed.stem
    assert Path(row["file_path"]) == managed.resolve()
    assert json.loads(row["tags"]) == ["research", "AI-Research"]
    assert unmanaged.read_text(encoding="utf-8") == "manual-note-must-survive"
    assert obsidian_config.read_text(encoding="utf-8") == '{"showLineNumber":true}'
    assert stat.S_IMODE(notes_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(managed.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "arguments",
    (
        {"title": "", "content": "public"},
        {"title": "Bad\nTitle", "content": "public"},
        {"title": "Bad\u2028Title", "content": "public"},
        {"title": "Bad\u202eTitle", "content": "public"},
        {"title": "Valid", "content": "bad\rcontent"},
        {
            "title": "Valid",
            "content": "public",
            "sources": ["file:///private/report.txt"],
        },
        {
            "title": "Valid",
            "content": "public",
            "sources": ["https://user:password@example.com/report"],
        },
        {
            "title": "Valid",
            "content": "public",
            "sources": ["https://example.com/not valid"],
        },
        {"title": "Valid", "content": "public", "tags": ["/"]},
    ),
)
def test_research_service_rejects_invalid_payload_without_storage_mutation(
    tmp_path: Path,
    arguments: dict[str, object],
) -> None:
    store = _initialized_store(tmp_path)
    notes_dir = tmp_path / "notes"
    service = ObsidianResearchService(store, notes_dir)

    with pytest.raises(ObsidianResearchError):
        service.save(**arguments)  # type: ignore[arg-type]

    assert store.list_notes() == []
    assert not notes_dir.exists() or list(notes_dir.iterdir()) == []


def test_research_service_removes_file_when_database_registration_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _initialized_store(tmp_path)
    notes_dir = tmp_path / "notes"
    service = ObsidianResearchService(store, notes_dir)

    def fail_insert(*args: object, **kwargs: object) -> NoReturn:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(store, "insert_note", fail_insert)

    with pytest.raises(ObsidianResearchError, match="đăng ký"):
        service.save(title="Public research", content="Public summary")

    assert store.list_notes() == []
    assert list(notes_dir.glob("*.md")) == []


def test_research_service_rejects_symlink_vault_without_writing_target(
    tmp_path: Path,
) -> None:
    store = _initialized_store(tmp_path)
    target = tmp_path / "real-vault"
    target.mkdir()
    notes_dir = tmp_path / "linked-vault"
    notes_dir.symlink_to(target, target_is_directory=True)

    with pytest.raises(ObsidianResearchError, match="vault"):
        ObsidianResearchService(store, notes_dir).save(
            title="Public research",
            content="Public summary",
        )

    assert store.list_notes() == []
    assert list(target.iterdir()) == []


def test_research_note_is_included_by_existing_encrypted_backup_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(backup_archive_module, "_SCRYPT_N", 1 << 10)
    data_dir = tmp_path / "data"
    notes_dir = tmp_path / "notes"
    store = DataStore(data_dir)
    store.initialize()
    ObsidianResearchService(store, notes_dir).save(
        title="Public research",
        content="Public summary",
        sources=["https://example.com/source"],
    )
    archive = tmp_path / "backup.tlbackup"
    backup = BackupService(
        data_dir,
        notes_dir,
        tmp_path / "scheduler_receipts.json",
    )

    created = backup.create(
        archive,
        "correct horse battery staple",
        confirmed_stopped=True,
        snapshot_id="b" * 32,
    )
    verified = backup.verify(archive, "correct horse battery staple")

    assert created.file_count == 2
    assert verified.snapshot_id == "b" * 32
    assert verified.file_count == 2


@pytest.mark.asyncio
async def test_research_tool_requires_exact_public_approval_and_returns_fixed_ack(
    tmp_path: Path,
) -> None:
    store = _initialized_store(tmp_path)
    notes_dir = tmp_path / "notes"
    tool = SaveResearchNoteTool(ObsidianResearchService(store, notes_dir))
    arguments: dict[str, object] = {
        "title": "Public title",
        "content": "Public summary",
        "sources": ["https://example.com/public"],
        "tags": ["public"],
    }

    direct = await tool.execute(**arguments)
    assert not direct.success
    assert direct.classification is DataClassification.PUBLIC
    assert store.list_notes() == []

    with execution_authorization(
        _authorization(
            tool,
            arguments,
            session_mode=SessionMode.LOCAL_ASSISTANT,
            classification=DataClassification.LOCAL_ONLY,
        )
    ):
        wrong_mode = await tool.execute(**arguments)
    assert not wrong_mode.success
    assert store.list_notes() == []

    with execution_authorization(_authorization(tool, arguments)):
        approved = await tool.execute(**arguments)

    assert approved.success
    assert approved.classification is DataClassification.PUBLIC
    assert approved.output == "Đã lưu ghi chú nghiên cứu vào vault Obsidian local."
    assert "Public title" not in approved.output
    assert tool.risk_level is RiskLevel.LOCAL_WRITE
    assert tool.output_classification is DataClassification.PUBLIC
    assert tool.allowed_session_modes == frozenset({SessionMode.PUBLIC_RESEARCH})
    assert tool.routing_fallback_enabled is False
    assert tool.approval_scope(arguments) == "obsidian:research:create"
    assert tool.persistent_approval_revision is None
    assert len(store.list_notes()) == 1
    assert len(list(notes_dir.glob("research-*.md"))) == 1


@pytest.mark.asyncio
async def test_research_tool_maps_storage_detail_to_public_generic_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _initialized_store(tmp_path)
    service = ObsidianResearchService(store, tmp_path / "private-vault-name")
    tool = SaveResearchNoteTool(service)
    arguments: dict[str, object] = {
        "title": "Public title",
        "content": "Public summary",
    }

    def fail_save(**kwargs: object) -> NoReturn:
        raise ObsidianResearchError("secret vault detail")

    monkeypatch.setattr(service, "save", fail_save)
    with execution_authorization(_authorization(tool, arguments)):
        result = await tool.execute(**arguments)

    assert not result.success
    assert result.classification is DataClassification.PUBLIC
    assert result.error == "Không thể lưu ghi chú nghiên cứu an toàn."
    assert "secret" not in result.error
    assert "private-vault-name" not in result.error
    assert store.list_notes() == []
