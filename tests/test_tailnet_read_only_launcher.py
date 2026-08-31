"""Offline contract for the explicit TAILNET_READ_ONLY launcher."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.config.settings import Settings
from src.interfaces import cli
from src.services.backup import BackupError, BackupMetadata


def _settings(tmp_path: Path, *, api_key: str = "a" * 32) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_enabled=True,
        api_key=api_key,
        api_auth_required=True,
    )


def test_explicit_launcher_binds_loopback_and_exact_read_only_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path))

    def fake_run(app: object, **kwargs: object) -> None:
        captured.update(app=app, **kwargs)

    monkeypatch.setattr(cli.uvicorn, "run", fake_run)

    result = CliRunner().invoke(cli.app, ["serve-tailnet-read-only"])

    assert result.exit_code == 0
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8000
    assert captured["reload"] is False
    with TestClient(captured["app"]) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None
        capabilities = client.get(
            "/access-capabilities",
            headers={"X-API-Key": "a" * 32},
        )
    assert capabilities.status_code == 200
    assert capabilities.json()["profile"] == "tailnet_read_only"
    assert capabilities.json()["read_only"] is True


def test_explicit_launcher_fails_before_uvicorn_without_server_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path, api_key=""))

    def fake_run(*args: object, **kwargs: object) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(cli.uvicorn, "run", fake_run)

    result = CliRunner().invoke(cli.app, ["serve-tailnet-read-only"])

    assert result.exit_code == 1
    assert called is False
    assert "TAILNET_READ_ONLY cần API_AUTH_REQUIRED=true" in result.output


@pytest.mark.parametrize("invalid_key", ["a" * 31, "a" * 33, "G" * 32])
def test_explicit_launcher_rejects_noncanonical_server_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    invalid_key: str,
) -> None:
    called = False
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path, api_key=invalid_key))

    def fake_run(*args: object, **kwargs: object) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(cli.uvicorn, "run", fake_run)

    result = CliRunner().invoke(cli.app, ["serve-tailnet-read-only"])

    assert result.exit_code == 1
    assert called is False
    assert "API_KEY hex đúng 32 ký tự" in result.output
    assert invalid_key not in result.output


class _VerifiedBackup:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[Path, str]] = []

    def verify(self, archive: Path, passphrase: str) -> BackupMetadata:
        self.calls.append((archive, passphrase))
        if self.fail:
            raise BackupError("synthetic verification failure")
        return BackupMetadata(
            snapshot_id="b" * 32,
            created_at="2026-08-25T00:00:00+00:00",
            file_count=1,
            total_bytes=1,
            archive_sha256="c" * 64,
        )


def test_todo_write_launcher_requires_verified_backup_and_disables_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    backup = _VerifiedBackup()
    archive = tmp_path / "verified.tlbackup"
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path))
    monkeypatch.setattr(cli, "_backup_service", lambda: backup)
    monkeypatch.setattr(cli, "_prompt_backup_passphrase", lambda **_kwargs: "passphrase")

    def fake_run(app: object, **kwargs: object) -> None:
        captured.update(app=app, **kwargs)

    monkeypatch.setattr(cli.uvicorn, "run", fake_run)
    result = CliRunner().invoke(
        cli.app,
        ["serve-tailnet-todo-write", "--verified-backup", str(archive)],
    )

    assert result.exit_code == 0
    assert backup.calls == [(archive, "passphrase")]
    assert captured["host"] == "127.0.0.1"
    assert captured["reload"] is False
    with TestClient(captured["app"]) as client:
        assert client.app.state.agent is None
        assert client.app.state.scheduler is None
        capability = client.get(
            "/access-capabilities",
            headers={"X-API-Key": "a" * 32},
        ).json()
    assert capability["profile"] == "tailnet_todo_write"
    assert capability["persistent_approval_allowed"] is False


def test_todo_write_launcher_fails_before_server_when_backup_is_not_verified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False
    backup = _VerifiedBackup(fail=True)
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path))
    monkeypatch.setattr(cli, "_backup_service", lambda: backup)
    monkeypatch.setattr(cli, "_prompt_backup_passphrase", lambda **_kwargs: "passphrase")

    def fake_run(*_args: object, **_kwargs: object) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(cli.uvicorn, "run", fake_run)
    result = CliRunner().invoke(
        cli.app,
        [
            "serve-tailnet-todo-write",
            "--verified-backup",
            str(tmp_path / "invalid.tlbackup"),
        ],
    )

    assert result.exit_code == 1
    assert called is False
    assert "Không thể kích hoạt remote write" in result.output
