from __future__ import annotations

import pytest

from src.core.secretary_activation import (
    SecretaryActivationScope,
    SecretaryConnectionProfile,
    evaluate_secretary_activation,
)


def _profile(
    scope: SecretaryActivationScope = SecretaryActivationScope.STAGED_WORK_RESULT,
) -> SecretaryConnectionProfile:
    return SecretaryConnectionProfile(
        account_alias="company-pro",
        profile_name="phase28-company-pro",
        tunnel_id="tunnel_" + "a" * 32,
        app_id="asdk_app_" + "b" * 32,
        organization_id="org-Synthetic123456",
        workspace_id="11111111-2222-4333-8444-555555555555",
        scope=scope,
    )


def _ready_values(profile: SecretaryConnectionProfile) -> dict[str, object]:
    return {
        "expected_profile_fingerprint": profile.fingerprint,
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
        "catalog_names": sorted(profile.tool_names),
    }


def test_exact_profile_and_runtime_snapshot_pass() -> None:
    profile = _profile()

    report = evaluate_secretary_activation(profile, **_ready_values(profile))

    assert report.ready is True
    assert report.failures == ()
    assert report.profile_fingerprint == profile.fingerprint
    assert profile.tool_names == {"secretary_stage_work_result"}


def test_account_workspace_tunnel_catalog_and_health_mismatch_fail_closed() -> None:
    profile = _profile()
    values = _ready_values(profile)
    values["expected_profile_fingerprint"] = "0" * 64
    values["tunnel_status"] = {
        "process_running": True,
        "healthy": False,
        "ready": False,
        "tunnel": {
            "id": "tunnel_" + "c" * 32,
            "organization_ids": [],
            "workspace_ids": [],
        },
    }
    values["app_status"] = {
        "id": "asdk_app_" + "d" * 32,
        "workspace_id": "99999999-2222-4333-8444-555555555555",
        "account_alias": "personal-pro",
    }
    values["assistant_health_status"] = 503
    values["n8n_health_status"] = 0
    values["catalog_names"] = ["secretary_stage_work_result", "approve"]

    report = evaluate_secretary_activation(profile, **values)

    assert report.ready is False
    assert set(report.failures) == {
        "profile_fingerprint_mismatch",
        "tunnel_not_ready",
        "tunnel_id_mismatch",
        "organization_not_associated",
        "workspace_not_associated",
        "app_id_mismatch",
        "app_workspace_mismatch",
        "account_alias_mismatch",
        "assistant_not_ready",
        "n8n_not_ready",
        "tool_catalog_mismatch",
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("account_alias", "Company Pro"),
        ("profile_name", "x"),
        ("tunnel_id", "tunnel_wrong"),
        ("app_id", "asdk_app_wrong"),
        ("organization_id", "org-x"),
        ("workspace_id", "not-a-uuid"),
    ],
)
def test_profile_identifiers_are_bounded(field: str, value: str) -> None:
    values = {
        "account_alias": "company-pro",
        "profile_name": "phase28-company-pro",
        "tunnel_id": "tunnel_" + "a" * 32,
        "app_id": "asdk_app_" + "b" * 32,
        "organization_id": "org-Synthetic123456",
        "workspace_id": "11111111-2222-4333-8444-555555555555",
        "scope": SecretaryActivationScope.STAGED_WORK_RESULT,
    }
    values[field] = value

    with pytest.raises(ValueError, match="^secretary_connection_profile_invalid$"):
        SecretaryConnectionProfile(**values)  # type: ignore[arg-type]


def test_read_only_and_staged_catalogs_are_separate() -> None:
    read_profile = _profile(SecretaryActivationScope.READ_ONLY)
    staged_profile = _profile(SecretaryActivationScope.STAGED_WORK_RESULT)

    assert len(read_profile.tool_names) == 6
    assert staged_profile.tool_names == {"secretary_stage_work_result"}
    assert read_profile.fingerprint != staged_profile.fingerprint


def test_context_exchange_scope_has_only_preview_and_one_shot_consume() -> None:
    profile = _profile(SecretaryActivationScope.CONTEXT_EXCHANGE)

    assert profile.tool_names == {
        "secretary_stage_context_package",
        "secretary_consume_context_package",
    }
    report = evaluate_secretary_activation(profile, **_ready_values(profile))
    assert report.ready is True
    assert report.failures == ()
