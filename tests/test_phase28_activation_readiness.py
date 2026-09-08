from __future__ import annotations

import json
from pathlib import Path

from scripts.phase28_activation_readiness import evaluate_snapshot, main
from src.core.secretary_activation import (
    SecretaryActivationScope,
    SecretaryConnectionProfile,
)


def _snapshot() -> tuple[dict[str, object], SecretaryConnectionProfile]:
    profile = SecretaryConnectionProfile(
        account_alias="company-pro",
        profile_name="phase28-company-pro",
        tunnel_id="tunnel_" + "a" * 32,
        app_id="asdk_app_" + "b" * 32,
        organization_id="org-Synthetic123456",
        workspace_id="11111111-2222-4333-8444-555555555555",
        scope=SecretaryActivationScope.STAGED_WORK_RESULT,
    )
    return (
        {
            "profile": {
                "account_alias": profile.account_alias,
                "profile_name": profile.profile_name,
                "tunnel_id": profile.tunnel_id,
                "app_id": profile.app_id,
                "organization_id": profile.organization_id,
                "workspace_id": profile.workspace_id,
                "scope": profile.scope.value,
            },
            "tunnel_status": {
                "process_running": True,
                "healthy": True,
                "ready": True,
                "tunnel": {
                    "id": profile.tunnel_id,
                    "organization_ids": [profile.organization_id],
                    "workspace_ids": [profile.workspace_id],
                },
            },
            "app_status": {
                "id": profile.app_id,
                "workspace_id": profile.workspace_id,
                "account_alias": profile.account_alias,
            },
            "assistant_health_status": 200,
            "n8n_health_status": 200,
            "catalog_names": ["secretary_stage_work_result"],
        },
        profile,
    )


def test_snapshot_reports_only_non_secret_readiness_fields() -> None:
    snapshot, profile = _snapshot()

    result = evaluate_snapshot(
        snapshot,
        expected_profile_fingerprint=profile.fingerprint,
    )

    assert result == {
        "ready": True,
        "profile_fingerprint": profile.fingerprint,
        "failures": [],
    }


def test_cli_fails_closed_without_echoing_invalid_snapshot(
    tmp_path: Path,
    capsys,
) -> None:
    input_path = tmp_path / "snapshot.json"
    input_path.write_text(
        json.dumps({"secret": "must-not-be-echoed"}),
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--input",
            str(input_path),
            "--expected-profile-fingerprint",
            "0" * 64,
        ]
    )

    assert exit_code == 2
    output = capsys.readouterr().out
    assert json.loads(output) == {
        "ready": False,
        "failures": ["activation_snapshot_invalid"],
    }
    assert "must-not-be-echoed" not in output


def test_cli_returns_one_for_valid_but_not_ready_snapshot(
    tmp_path: Path,
    capsys,
) -> None:
    snapshot, profile = _snapshot()
    snapshot["n8n_health_status"] = 503
    input_path = tmp_path / "snapshot.json"
    input_path.write_text(json.dumps(snapshot), encoding="utf-8")

    exit_code = main(
        [
            "--input",
            str(input_path),
            "--expected-profile-fingerprint",
            profile.fingerprint,
        ]
    )

    assert exit_code == 1
    assert json.loads(capsys.readouterr().out) == {
        "ready": False,
        "profile_fingerprint": profile.fingerprint,
        "failures": ["n8n_not_ready"],
    }
