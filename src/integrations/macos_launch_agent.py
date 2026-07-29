"""Generate a narrow macOS LaunchAgent definition for Morning Briefing."""

from __future__ import annotations

import os
import plistlib
from pathlib import Path
from zoneinfo import ZoneInfo

from src.services.morning_briefing import parse_clock_time

MORNING_BRIEFING_LAUNCH_AGENT_LABEL = "com.troly.local.morning-briefing"


def build_morning_briefing_launch_agent(
    *,
    python_executable: Path,
    project_dir: Path,
    data_dir: Path,
    timezone_name: str = "Asia/Ho_Chi_Minh",
    not_before: str = "07:00",
) -> dict[str, object]:
    launch_time = parse_clock_time(not_before)
    ZoneInfo(timezone_name)
    # Keep the virtualenv entry path intact. Resolving its interpreter symlink
    # would bypass pyvenv.cfg and run the system Python without project deps.
    python_path = python_executable.expanduser().absolute()
    project_path = project_dir.expanduser().resolve()
    data_path = data_dir.expanduser().resolve()

    return {
        "Label": MORNING_BRIEFING_LAUNCH_AGENT_LABEL,
        "ProgramArguments": [
            str(python_path),
            "-m",
            "src.interfaces.cli",
            "morning-briefing-run",
            "--data-dir",
            str(data_path),
            "--timezone",
            timezone_name,
            "--not-before",
            not_before,
        ],
        "WorkingDirectory": str(project_path),
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Background",
        "RunAtLoad": True,
        "StartCalendarInterval": {
            "Hour": launch_time.hour,
            "Minute": launch_time.minute,
        },
        "Umask": 0o077,
    }


def write_morning_briefing_launch_agent(
    output: Path,
    *,
    python_executable: Path,
    project_dir: Path,
    data_dir: Path,
    timezone_name: str = "Asia/Ho_Chi_Minh",
    not_before: str = "07:00",
) -> Path:
    config = build_morning_briefing_launch_agent(
        python_executable=python_executable,
        project_dir=project_dir,
        data_dir=data_dir,
        timezone_name=timezone_name,
        not_before=not_before,
    )
    destination = output.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with destination.open("xb") as handle:
            plistlib.dump(config, handle, fmt=plistlib.FMT_XML, sort_keys=True)
    except FileExistsError:
        raise FileExistsError("File LaunchAgent đã tồn tại; không ghi đè.") from None
    os.chmod(destination, 0o600)
    return destination
