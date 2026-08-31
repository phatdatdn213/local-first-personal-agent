"""Code-owned runtime composition for the Personal Assistant.

This module owns source-layout discovery and the conversion of relative
configuration paths into project-root paths.  Domain services, stores and the
Agent remain in their existing modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from src.config.settings import Settings
from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridge,
    OrchestratorCloudBridgeError,
    SubprocessOrchestratorCloudBridge,
    UnavailableOrchestratorCloudBridge,
)

_USE_PROJECT_ENV = object()
_PROJECT_PATH_FIELDS = (
    "data_dir",
    "skills_dir",
    "rules_dir",
    "approval_grants_path",
    "mcp_config_path",
    "notes_dir",
    "google_calendar_token_path",
    "google_calendar_credentials_path",
)


class _SettingsFactory(Protocol):
    def __call__(self, *, _env_file: Path | None) -> Settings: ...


@dataclass(frozen=True)
class AssistantProjectLayout:
    """Exact source layout used by runtime composition."""

    project_root: Path
    workspace_root: Path
    orchestrator_root: Path

    @classmethod
    def from_project_root(cls, project_root: Path) -> AssistantProjectLayout:
        if not isinstance(project_root, Path):
            raise TypeError("project_root must be pathlib.Path")
        resolved = project_root.resolve()
        return cls(
            project_root=resolved,
            workspace_root=resolved.parent,
            orchestrator_root=resolved.parent / "orchestrator-agent",
        )


def default_project_layout() -> AssistantProjectLayout:
    """Discover canonical roots from installed source, never from CWD."""

    return AssistantProjectLayout.from_project_root(Path(__file__).resolve().parents[1])


def _project_path(project_root: Path, value: Path) -> Path:
    return value if value.is_absolute() else (project_root / value).resolve()


def _resolved_read_roots(project_root: Path, value: str) -> str:
    roots = [item.strip() for item in value.split(",") if item.strip()]
    if not roots:
        roots = ["."]
    return ",".join(str(_project_path(project_root, Path(item))) for item in roots)


def resolve_runtime_settings(
    settings: Settings,
    *,
    layout: AssistantProjectLayout | None = None,
) -> Settings:
    """Return settings whose relative filesystem paths are project-root based."""

    if not isinstance(settings, Settings):
        raise TypeError("settings must be Settings")
    selected_layout = layout or default_project_layout()
    updates: dict[str, object] = {
        name: _project_path(
            selected_layout.project_root,
            cast(Path, getattr(settings, name)),
        )
        for name in _PROJECT_PATH_FIELDS
    }
    if settings.scheduler_receipts_path is not None:
        updates["scheduler_receipts_path"] = _project_path(
            selected_layout.project_root,
            settings.scheduler_receipts_path,
        )
    updates["read_file_roots"] = _resolved_read_roots(
        selected_layout.project_root,
        settings.read_file_roots,
    )
    resolved = settings.model_copy(update=updates)
    if not isinstance(resolved, Settings):  # pragma: no cover - Pydantic contract.
        raise TypeError("settings copy must remain Settings")
    return resolved


def load_runtime_settings(
    *,
    layout: AssistantProjectLayout | None = None,
    env_file: Path | None | object = _USE_PROJECT_ENV,
) -> Settings:
    """Load runtime settings from the project-root env file and anchor paths.

    Tests and env-independent commands can pass ``env_file=None`` explicitly.
    The function never searches the caller's current working directory.
    """

    selected_layout = layout or default_project_layout()
    if env_file is _USE_PROJECT_ENV:
        selected_env_file: Path | None = selected_layout.project_root / ".env"
    elif env_file is None or isinstance(env_file, Path):
        selected_env_file = env_file
    else:
        raise TypeError("env_file must be pathlib.Path or None")
    settings_factory = cast(_SettingsFactory, Settings)
    return resolve_runtime_settings(
        settings_factory(_env_file=selected_env_file),
        layout=selected_layout,
    )


def build_default_orchestrator_cloud_bridge(
    *,
    layout: AssistantProjectLayout | None = None,
) -> OrchestratorCloudBridge:
    """Build the fixed sibling Orchestrator bridge or a fail-closed adapter."""

    selected_layout = layout or default_project_layout()
    try:
        return SubprocessOrchestratorCloudBridge(selected_layout.orchestrator_root)
    except OrchestratorCloudBridgeError:
        return UnavailableOrchestratorCloudBridge()


__all__ = [
    "AssistantProjectLayout",
    "build_default_orchestrator_cloud_bridge",
    "default_project_layout",
    "load_runtime_settings",
    "resolve_runtime_settings",
]
