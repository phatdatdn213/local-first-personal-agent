"""Tests for project-root runtime composition on a clean source checkout."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import composition
from src.composition import (
    AssistantProjectLayout,
    load_runtime_settings,
    resolve_runtime_settings,
)
from src.config.settings import Settings
from src.integrations import orchestrator_cloud


def test_project_layout_is_derived_from_source_instead_of_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_project = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)

    layout = composition.default_project_layout()

    assert layout.project_root == expected_project
    assert layout.workspace_root == expected_project.parent
    assert layout.orchestrator_root == expected_project.parent / "orchestrator-agent"


def test_runtime_settings_anchor_relative_paths_to_project_root(tmp_path: Path) -> None:
    project_root = tmp_path / "checkout" / "tro-li-ca-nhan"
    layout = AssistantProjectLayout.from_project_root(project_root)
    settings = Settings(
        _env_file=None,
        data_dir=Path("data"),
        notes_dir=Path("data/notes"),
        approval_grants_path=Path("data/approvals.json"),
        scheduler_receipts_path=Path("data/scheduler.json"),
        rules_dir=Path("rules"),
        skills_dir=Path("skills"),
        mcp_config_path=Path("mcp_servers.json"),
        read_file_roots=".,shared",
    )

    resolved = resolve_runtime_settings(settings, layout=layout)

    assert resolved.data_dir == project_root / "data"
    assert resolved.notes_dir == project_root / "data" / "notes"
    assert resolved.approval_grants_path == project_root / "data" / "approvals.json"
    assert resolved.effective_scheduler_receipts_path == project_root / "data" / "scheduler.json"
    assert resolved.rules_dir == project_root / "rules"
    assert resolved.skills_dir == project_root / "skills"
    assert resolved.mcp_config_path == project_root / "mcp_servers.json"
    assert resolved.allowed_read_roots == [project_root, project_root / "shared"]


def test_runtime_settings_keep_absolute_paths_and_skip_env_file(tmp_path: Path) -> None:
    project_root = tmp_path / "checkout" / "tro-li-ca-nhan"
    external_data = tmp_path / "external-data"
    layout = AssistantProjectLayout.from_project_root(project_root)

    resolved = resolve_runtime_settings(
        Settings(_env_file=None, data_dir=external_data),
        layout=layout,
    )
    without_env = load_runtime_settings(layout=layout, env_file=None)

    assert resolved.data_dir == external_data
    assert without_env.rules_dir == project_root / "rules"


def test_composition_builds_only_the_fixed_sibling_bridge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    layout = AssistantProjectLayout.from_project_root(tmp_path / "workspace" / "tro-li-ca-nhan")
    seen: list[Path] = []
    sentinel = object()

    def fake_bridge(project_root: Path) -> object:
        seen.append(project_root)
        return sentinel

    monkeypatch.setattr(composition, "SubprocessOrchestratorCloudBridge", fake_bridge)

    assert composition.build_default_orchestrator_cloud_bridge(layout=layout) is sentinel
    assert seen == [layout.orchestrator_root]


def test_legacy_bridge_builder_delegates_to_composition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = object()
    monkeypatch.setattr(
        composition,
        "build_default_orchestrator_cloud_bridge",
        lambda: sentinel,
    )

    assert orchestrator_cloud.build_default_orchestrator_cloud_bridge() is sentinel
