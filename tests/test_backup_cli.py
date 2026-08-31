"""CLI boundaries for encrypted local backup and destructive restore."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from src.config.settings import Settings
import src.interfaces.cli as cli
from src.services.backup import BackupError, BackupMetadata, RestoreResult


PASSPHRASE = "test-passphrase-strong"
SNAPSHOT_ID = "a" * 32


def _metadata() -> BackupMetadata:
    return BackupMetadata(
        snapshot_id=SNAPSHOT_ID,
        created_at="2026-07-26T00:00:00+00:00",
        file_count=3,
        total_bytes=4_096,
        archive_sha256="b" * 64,
    )


def _settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=data_dir,
        notes_dir=data_dir / "notes",
        approval_grants_path=data_dir / "approval_grants.json",
        scheduler_receipts_path=data_dir / "scheduler_receipts.json",
        scheduler_enabled=False,
    )


class FakeBackupService:
    def __init__(self) -> None:
        self.create_calls: list[tuple[Path, str, bool]] = []
        self.verify_calls: list[tuple[Path, str]] = []
        self.restore_calls: list[dict[str, Any]] = []
        self.create_error: BackupError | None = None

    def create(
        self,
        output_path: Path,
        passphrase: str,
        *,
        confirmed_stopped: bool,
    ) -> BackupMetadata:
        self.create_calls.append((output_path, passphrase, confirmed_stopped))
        if self.create_error is not None:
            raise self.create_error
        return _metadata()

    def verify(self, archive_path: Path, passphrase: str) -> BackupMetadata:
        self.verify_calls.append((archive_path, passphrase))
        return _metadata()

    def restore(
        self,
        archive_path: Path,
        passphrase: str,
        *,
        confirmed_stopped: bool,
        confirmation_snapshot_id: str,
        rollback_output: Path | None = None,
    ) -> RestoreResult:
        self.restore_calls.append(
            {
                "archive_path": archive_path,
                "passphrase": passphrase,
                "confirmed_stopped": confirmed_stopped,
                "confirmation_snapshot_id": confirmation_snapshot_id,
                "rollback_output": rollback_output,
            }
        )
        return RestoreResult(
            metadata=_metadata(),
            rollback_path=rollback_output,
            blocked_scheduled_tasks=2,
            receipt_quarantined=True,
        )


def _install_fake_service(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    service: FakeBackupService,
) -> list[tuple[Path, Path, Path]]:
    settings = _settings(tmp_path)
    constructor_calls: list[tuple[Path, Path, Path]] = []

    def factory(
        data_dir: Path,
        notes_dir: Path,
        scheduler_receipts_path: Path,
    ) -> FakeBackupService:
        constructor_calls.append((data_dir, notes_dir, scheduler_receipts_path))
        return service

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "BackupService", factory)
    return constructor_calls


def _forbidden(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("confirmation must be checked before prompt, settings or service")


def test_backup_requires_stopped_confirmation_before_prompt_or_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_prompt_backup_passphrase", _forbidden)
    monkeypatch.setattr(cli, "get_settings", _forbidden)
    monkeypatch.setattr(cli, "BackupService", _forbidden)

    result = CliRunner().invoke(
        cli.app,
        ["backup", "--output", str(tmp_path / "backup.tlbackup")],
    )

    assert result.exit_code == 2
    assert "cần --confirm-app-stopped" in result.stdout


@pytest.mark.parametrize(
    "arguments",
    [
        ["restore", "source.tlbackup", "--confirm-snapshot-id", SNAPSHOT_ID],
        ["restore", "source.tlbackup", "--confirm-app-stopped"],
    ],
)
def test_restore_requires_both_confirmations_before_prompt_or_service(
    arguments: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "_prompt_backup_passphrase", _forbidden)
    monkeypatch.setattr(cli, "get_settings", _forbidden)
    monkeypatch.setattr(cli, "BackupService", _forbidden)

    result = CliRunner().invoke(cli.app, arguments)

    assert result.exit_code == 2
    assert "Chưa restore" in result.stdout


def test_backup_uses_hidden_confirmed_passphrase_and_no_llm_bootstrap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = FakeBackupService()
    constructor_calls = _install_fake_service(monkeypatch, tmp_path, service)
    monkeypatch.setattr(cli, "bootstrap", _forbidden)
    output = tmp_path / "new-backup.tlbackup"

    result = CliRunner().invoke(
        cli.app,
        [
            "backup",
            "--output",
            str(output),
            "--confirm-app-stopped",
        ],
        input=f"{PASSPHRASE}\n{PASSPHRASE}\n",
    )

    rendered_stdout = "".join(result.stdout.splitlines())
    settings = _settings(tmp_path)
    assert result.exit_code == 0, result.output
    assert PASSPHRASE not in rendered_stdout
    assert service.create_calls == [(output, PASSPHRASE, True)]
    assert constructor_calls == [
        (
            settings.data_dir,
            settings.notes_dir,
            settings.effective_scheduler_receipts_path,
        )
    ]
    assert SNAPSHOT_ID in rendered_stdout
    assert output.name in rendered_stdout


def test_backup_verify_is_read_only_and_uses_one_hidden_prompt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = FakeBackupService()
    _install_fake_service(monkeypatch, tmp_path, service)
    archive = tmp_path / "source.tlbackup"

    result = CliRunner().invoke(
        cli.app,
        ["backup-verify", str(archive)],
        input=f"{PASSPHRASE}\n",
    )

    assert result.exit_code == 0, result.output
    assert PASSPHRASE not in result.stdout
    assert service.verify_calls == [(archive, PASSPHRASE)]
    assert service.create_calls == []
    assert service.restore_calls == []
    assert SNAPSHOT_ID in result.stdout


def test_restore_forwards_exact_snapshot_id_and_rollback_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = FakeBackupService()
    _install_fake_service(monkeypatch, tmp_path, service)
    archive = tmp_path / "source.tlbackup"
    rollback = tmp_path / "rollback.tlbackup"

    result = CliRunner().invoke(
        cli.app,
        [
            "restore",
            str(archive),
            "--confirm-app-stopped",
            "--confirm-snapshot-id",
            SNAPSHOT_ID,
            "--rollback-output",
            str(rollback),
        ],
        input=f"{PASSPHRASE}\n",
        terminal_width=500,
    )

    assert result.exit_code == 0, result.output
    assert PASSPHRASE not in result.stdout
    assert service.restore_calls == [
        {
            "archive_path": archive,
            "passphrase": PASSPHRASE,
            "confirmed_stopped": True,
            "confirmation_snapshot_id": SNAPSHOT_ID,
            "rollback_output": rollback,
        }
    ]
    assert "Task scheduler bị block: 2" in result.stdout
    assert "Scheduler receipt đã quarantine: có" in result.stdout
    assert rollback.name in result.stdout


def test_backup_error_has_nonzero_exit_without_echoing_passphrase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = FakeBackupService()
    service.create_error = BackupError("expected safe failure")
    _install_fake_service(monkeypatch, tmp_path, service)

    result = CliRunner().invoke(
        cli.app,
        [
            "backup",
            "--output",
            str(tmp_path / "new.tlbackup"),
            "--confirm-app-stopped",
        ],
        input=f"{PASSPHRASE}\n{PASSPHRASE}\n",
    )

    assert result.exit_code == 1
    assert "expected safe failure" in result.stdout
    assert PASSPHRASE not in result.stdout


@pytest.mark.parametrize(
    "command", [["backup", "--help"], ["backup-verify", "--help"], ["restore", "--help"]]
)
def test_maintenance_commands_never_accept_passphrase_argument(command: list[str]) -> None:
    result = CliRunner().invoke(cli.app, command)

    assert result.exit_code == 0
    assert "--passphrase" not in result.stdout
