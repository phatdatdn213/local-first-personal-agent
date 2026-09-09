from __future__ import annotations

import copy
import json

import pytest

from scripts.phase34_integrated_security import (
    WorkflowAuditError,
    audit_export,
    build_export,
    main,
)


def test_integrated_export_is_versioned_inactive_and_security_audited() -> None:
    bundle = build_export()
    report = audit_export(bundle)
    assert report["terminal"] is True
    assert report["workflow_count"] == 7
    assert report["mcp_trigger_count"] == 2
    assert report["tool_names"] == [
        "secretary_consume_context_package",
        "secretary_stage_context_package",
        "secretary_stage_work_result",
    ]
    for counter in (
        "credential_value_count",
        "unprotected_webhook_count",
        "dangerous_node_count",
        "automatic_retry_count",
        "execution_payload_persistence_count",
    ):
        assert report[counter] == 0
    assert all(workflow["active"] is False for workflow in bundle["workflows"])


@pytest.mark.parametrize(
    ("mutation", "error"),
    [
        (
            lambda bundle: bundle["workflows"][0]["nodes"][0]["credentials"].clear(),
            "n8n_unprotected_mcp_denied",
        ),
        (
            lambda bundle: bundle["workflows"][2]["nodes"][1].update(
                {"type": "n8n-nodes-base.executeCommand"}
            ),
            "n8n_node_not_allowlisted",
        ),
        (
            lambda bundle: bundle["workflows"][2]["nodes"][1]["parameters"].update(
                {"url": "https://example.com/hook"}
            ),
            "n8n_non_loopback_http_denied",
        ),
        (
            lambda bundle: bundle["workflows"][2]["nodes"][1].update({"retryOnFail": True}),
            "n8n_retry_denied",
        ),
    ],
)
def test_integrated_audit_fails_closed(mutation, error: str) -> None:
    bundle = copy.deepcopy(build_export())
    mutation(bundle)
    with pytest.raises(WorkflowAuditError, match=f"^{error}$"):
        audit_export(bundle)


def test_integrated_export_rejects_credential_values_even_with_rehashed_catalog() -> None:
    bundle = build_export()
    workflow = bundle["workflows"][2]
    workflow["credential_data"] = {"token": "must-not-be-exported"}
    # The secret scan runs before accepting the stored fingerprints.
    with pytest.raises(WorkflowAuditError, match="^n8n_credential_value_denied$"):
        audit_export(bundle)


def test_cli_writes_n8n_importable_array_and_separate_version_manifest(tmp_path) -> None:
    output = tmp_path / "phase34-integrated-v1.json"
    assert main(["--output", str(output)]) == 0
    workflows = json.loads(output.read_text(encoding="utf-8"))
    manifest = json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert isinstance(workflows, list) and len(workflows) == 7
    assert manifest["schema_version"] == "phase34_integrated_n8n_export.v1"
    assert manifest["export_version"] == "2026-09-08.1"
    assert "workflows" not in manifest
