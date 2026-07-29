"""LaunchAgent definition stays narrow, local and secret-free."""

from __future__ import annotations

import plistlib
import stat
from pathlib import Path

import pytest

from src.integrations.macos_launch_agent import (
    MORNING_BRIEFING_LAUNCH_AGENT_LABEL,
    build_morning_briefing_launch_agent,
    write_morning_briefing_launch_agent,
)


def test_launch_agent_runs_on_load_and_after_missed_0700(tmp_path: Path) -> None:
    project = tmp_path / "project"
    data = project / "data"
    python = tmp_path / "venv" / "bin" / "python"

    config = build_morning_briefing_launch_agent(
        python_executable=python,
        project_dir=project,
        data_dir=data,
    )

    assert config["Label"] == MORNING_BRIEFING_LAUNCH_AGENT_LABEL
    assert config["RunAtLoad"] is True
    assert config["StartCalendarInterval"] == {"Hour": 7, "Minute": 0}
    assert config["LimitLoadToSessionType"] == "Aqua"
    assert config["Umask"] == 0o077
    arguments = config["ProgramArguments"]
    assert isinstance(arguments, list)
    assert arguments[:4] == [
        str(python.absolute()),
        "-m",
        "src.interfaces.cli",
        "morning-briefing-run",
    ]
    assert "--data-dir" in arguments
    assert "--timezone" in arguments
    assert "--not-before" in arguments
    assert "EnvironmentVariables" not in config
    assert "KeepAlive" not in config
    assert all("TOKEN" not in str(item).upper() for item in arguments)


def test_launch_agent_writer_is_parseable_private_and_no_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "generated" / "morning.plist"
    result = write_morning_briefing_launch_agent(
        output,
        python_executable=Path("/usr/bin/python3"),
        project_dir=tmp_path / "project",
        data_dir=tmp_path / "project" / "data",
        not_before="08:15",
    )

    with result.open("rb") as handle:
        config = plistlib.load(handle)
    assert config["StartCalendarInterval"] == {"Hour": 8, "Minute": 15}
    assert stat.S_IMODE(result.stat().st_mode) == 0o600

    with pytest.raises(FileExistsError, match="không ghi đè"):
        write_morning_briefing_launch_agent(
            output,
            python_executable=Path("/usr/bin/python3"),
            project_dir=tmp_path / "project",
            data_dir=tmp_path / "project" / "data",
        )


def test_launch_agent_rejects_invalid_time_or_timezone(tmp_path: Path) -> None:
    common = {
        "python_executable": Path("/usr/bin/python3"),
        "project_dir": tmp_path,
        "data_dir": tmp_path / "data",
    }
    with pytest.raises(ValueError):
        build_morning_briefing_launch_agent(**common, not_before="25:00")
    with pytest.raises(Exception):
        build_morning_briefing_launch_agent(
            **common,
            timezone_name="Not/A-Timezone",
        )
