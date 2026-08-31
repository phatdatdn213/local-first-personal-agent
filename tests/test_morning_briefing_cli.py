"""CLI Morning Briefing runs without Agent, LLM, network or .env settings."""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import src.interfaces.cli as cli
from src.memory.store import DataStore
from src.services.morning_briefing import (
    MorningBriefingRunResult,
    MorningBriefingStatus,
)


def _forbidden(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("Morning Briefing must not use Agent settings or bootstrap")


def test_run_command_uses_explicit_local_arguments_without_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    store = DataStore(data_dir)
    store.initialize()
    calls: list[dict[str, Any]] = []

    class FakeService:
        def __init__(
            self,
            received_store: DataStore,
            notifier: object,
            *,
            timezone_name: str,
            not_before: time,
        ) -> None:
            calls.append(
                {
                    "db_path": received_store.db_path,
                    "notifier": notifier,
                    "timezone_name": timezone_name,
                    "not_before": not_before,
                }
            )

        def run(self) -> MorningBriefingRunResult:
            return MorningBriefingRunResult(
                status=MorningBriefingStatus.DELIVERED,
                local_date="2026-07-27",
                event_count=2,
                briefing_id=1,
            )

    monkeypatch.setattr(cli, "get_settings", _forbidden)
    monkeypatch.setattr(cli, "bootstrap", _forbidden)
    monkeypatch.setattr(cli, "MorningBriefingService", FakeService)

    result = CliRunner().invoke(
        cli.app,
        [
            "morning-briefing-run",
            "--data-dir",
            str(data_dir),
            "--timezone",
            "Asia/Ho_Chi_Minh",
            "--not-before",
            "07:00",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "2 lịch" in result.stdout
    assert calls[0]["db_path"] == data_dir / "assistant.db"
    assert calls[0]["timezone_name"] == "Asia/Ho_Chi_Minh"
    assert calls[0]["not_before"] == time(hour=7)


def test_run_command_does_not_create_a_database_at_the_wrong_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "wrong-data"
    monkeypatch.setattr(cli, "get_settings", _forbidden)
    monkeypatch.setattr(cli, "bootstrap", _forbidden)
    monkeypatch.setattr(cli, "MorningBriefingService", _forbidden)

    result = CliRunner().invoke(
        cli.app,
        ["morning-briefing-run", "--data-dir", str(missing)],
    )

    assert result.exit_code == 2
    assert "Không tìm thấy local database" in result.stdout
    assert not missing.exists()


def test_run_command_returns_nonzero_for_notification_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    DataStore(data_dir).initialize()

    class FailingService:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def run(self) -> MorningBriefingRunResult:
            return MorningBriefingRunResult(
                status=MorningBriefingStatus.NOTIFICATION_FAILED,
                local_date="2026-07-27",
                event_count=1,
                briefing_id=1,
            )

    monkeypatch.setattr(cli, "MorningBriefingService", FailingService)
    result = CliRunner().invoke(
        cli.app,
        ["morning-briefing-run", "--data-dir", str(data_dir)],
    )

    assert result.exit_code == 1
    assert "thông báo local thất bại" in result.stdout


def test_render_launch_agent_does_not_install_or_read_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    cli_path = project / "src" / "interfaces" / "cli.py"
    cli_path.parent.mkdir(parents=True)
    cli_path.write_text("# fixture", encoding="utf-8")
    output = tmp_path / "review" / "morning.plist"
    monkeypatch.setattr(cli, "get_settings", _forbidden)
    monkeypatch.setattr(cli, "bootstrap", _forbidden)

    result = CliRunner().invoke(
        cli.app,
        [
            "morning-briefing-render-launch-agent",
            "--output",
            str(output),
            "--project-dir",
            str(project),
            "--data-dir",
            str(project / "data"),
            "--python",
            "/usr/bin/python3",
        ],
    )

    assert result.exit_code == 0, result.output
    assert output.is_file()
    assert "LaunchAgents" not in str(output)
