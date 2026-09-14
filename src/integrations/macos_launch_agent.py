"""Generate narrow, secret-free macOS LaunchAgent definitions."""

from __future__ import annotations

import os
import plistlib
from pathlib import Path
from zoneinfo import ZoneInfo

from src.services.morning_briefing import parse_clock_time

MORNING_BRIEFING_LAUNCH_AGENT_LABEL = "com.troly.local.morning-briefing"
PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL = "com.troly.local.private-runtime"
SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL = "com.troly.local.encrypted-backup"


def _runtime_program_arguments(
    python_executable: Path,
    command: str,
    *arguments: str,
) -> list[str]:
    python_path = python_executable.expanduser().absolute()
    return [str(python_path), "-m", "src.interfaces.cli", command, *arguments]


def build_private_runtime_launch_agent(
    *,
    python_executable: Path,
    project_dir: Path,
    port: int = 8000,
) -> dict[str, object]:
    """Return the login-start definition; secrets stay in .env/Keychain."""

    if not 1 <= port <= 65535:
        raise ValueError("Port phải nằm trong khoảng 1..65535.")
    project_path = project_dir.expanduser().resolve()
    return {
        "Label": PRIVATE_RUNTIME_LAUNCH_AGENT_LABEL,
        "ProgramArguments": _runtime_program_arguments(
            python_executable,
            "private-runtime-run",
            "--port",
            str(port),
        ),
        "WorkingDirectory": str(project_path),
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Background",
        "RunAtLoad": True,
        "KeepAlive": False,
        "ThrottleInterval": 30,
        "Umask": 0o077,
    }


def build_scheduled_backup_launch_agent(
    *,
    python_executable: Path,
    project_dir: Path,
    output_dir: Path,
    hour: int = 3,
    minute: int = 15,
    retention: int = 14,
) -> dict[str, object]:
    """Return a bounded daily encrypted-backup definition."""

    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("Giờ backup không hợp lệ.")
    if not 2 <= retention <= 90:
        raise ValueError("Retention phải nằm trong khoảng 2..90.")
    project_path = project_dir.expanduser().resolve()
    backup_path = output_dir.expanduser().resolve()
    return {
        "Label": SCHEDULED_BACKUP_LAUNCH_AGENT_LABEL,
        "ProgramArguments": _runtime_program_arguments(
            python_executable,
            "scheduled-backup-run",
            "--output-dir",
            str(backup_path),
            "--retention",
            str(retention),
        ),
        "WorkingDirectory": str(project_path),
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Background",
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "Umask": 0o077,
    }


def _write_launch_agent(output: Path, config: dict[str, object]) -> Path:
    destination = output.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with destination.open("xb") as handle:
            plistlib.dump(config, handle, fmt=plistlib.FMT_XML, sort_keys=True)
    except FileExistsError:
        raise FileExistsError("File LaunchAgent đã tồn tại; không ghi đè.") from None
    os.chmod(destination, 0o600)
    return destination


def write_private_runtime_launch_agent(
    output: Path,
    *,
    python_executable: Path,
    project_dir: Path,
    port: int = 8000,
) -> Path:
    return _write_launch_agent(
        output,
        build_private_runtime_launch_agent(
            python_executable=python_executable,
            project_dir=project_dir,
            port=port,
        ),
    )


def write_scheduled_backup_launch_agent(
    output: Path,
    *,
    python_executable: Path,
    project_dir: Path,
    output_dir: Path,
    hour: int = 3,
    minute: int = 15,
    retention: int = 14,
) -> Path:
    return _write_launch_agent(
        output,
        build_scheduled_backup_launch_agent(
            python_executable=python_executable,
            project_dir=project_dir,
            output_dir=output_dir,
            hour=hour,
            minute=minute,
            retention=retention,
        ),
    )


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
    return _write_launch_agent(output, config)


def build_personal_os_launch_agent(
    *, python_executable: Path, project_dir: Path
) -> dict[str, object]:
    """Prepare only; caller must separately approve installation and lifecycle.

    Foreground supervisor is owned by launchd. KeepAlive=false prevents crash
    restart/replay; RunAtLoad runs at login, not before the user/keychain login.
    """
    project = project_dir.expanduser().resolve()
    return {
        "Label": "com.troly.local.personal-os",
        "ProgramArguments": [
            str(python_executable.expanduser().absolute()),
            str(project / "scripts/personal_os_runtime.py"),
            "supervise",
        ],
        "WorkingDirectory": str(project),
        "EnvironmentVariables": {
            "PYTHONPATH": str(project),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": "/usr/bin:/bin",
        },
        "LimitLoadToSessionType": "Aqua",
        "ProcessType": "Background",
        "RunAtLoad": True,
        "KeepAlive": False,
        "ThrottleInterval": 30,
        "Umask": 0o077,
    }
