#!/usr/bin/env python3
"""Build and audit the versioned n8n catalog for integrated acceptance.

The catalog is deliberately an inactive export.  It combines already-qualified
scopes without creating a wider MCP surface: Work Result and Context Exchange
remain separate authenticated workflows, and daily automations remain separate
loopback-only trigger workflows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.phase27_n8n_workflow import build_workflow as build_mcp_workflow
from scripts.phase33_n8n_workflows import build_workflows as build_daily_workflows


EXPORT_SCHEMA = "phase34_integrated_n8n_export.v1"
EXPORT_VERSION = "2026-09-08.1"
N8N_VERSION = "2.37.7"

_ALLOWED_NODE_TYPES = frozenset(
    {
        "@n8n/n8n-nodes-langchain.mcpTrigger",
        "@n8n/n8n-nodes-langchain.toolWorkflow",
        "n8n-nodes-base.executeWorkflowTrigger",
        "n8n-nodes-base.httpRequest",
        "n8n-nodes-base.scheduleTrigger",
    }
)
_FORBIDDEN_NODE_MARKERS = (
    "executecommand",
    "ssh",
    "readwritefile",
    "readbinaryfile",
    "writebinaryfile",
    "filesystem",
    "sqlite",
    "postgres",
    "mysql",
    "mssql",
    "oracle",
)
_LOOPBACK_URL = re.compile(r"^=?http://127\.0\.0\.1:\d{1,5}/")
_CREDENTIAL_VALUE_KEYS = frozenset(
    {"apikey", "api_key", "authorization", "password", "secret", "token"}
)


class WorkflowAuditError(ValueError):
    """A safe, payload-free workflow audit failure."""


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def fingerprint(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _walk(value: object):
    yield value
    if isinstance(value, Mapping):
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _credential_values_present(value: object) -> bool:
    if isinstance(value, Mapping):
        for key, child in value.items():
            normalized = str(key).replace("-", "_").lower()
            if normalized in _CREDENTIAL_VALUE_KEYS and isinstance(child, str) and child:
                return True
            if _credential_values_present(child):
                return True
    elif isinstance(value, list):
        return any(_credential_values_present(child) for child in value)
    return False


def _audit_nodes(nodes: object, *, nested: bool = False) -> tuple[int, int]:
    if not isinstance(nodes, list) or not nodes:
        raise WorkflowAuditError("n8n_nodes_invalid")
    node_count = 0
    mcp_count = 0
    for node in nodes:
        if not isinstance(node, Mapping):
            raise WorkflowAuditError("n8n_node_invalid")
        node_type = node.get("type")
        if not isinstance(node_type, str) or node_type not in _ALLOWED_NODE_TYPES:
            raise WorkflowAuditError("n8n_node_not_allowlisted")
        lowered = node_type.lower()
        if any(marker in lowered for marker in _FORBIDDEN_NODE_MARKERS):
            raise WorkflowAuditError("n8n_dangerous_node_denied")
        if node.get("retryOnFail") is True:
            raise WorkflowAuditError("n8n_retry_denied")
        node_count += 1
        parameters = node.get("parameters")
        if not isinstance(parameters, Mapping):
            raise WorkflowAuditError("n8n_node_parameters_invalid")
        if node_type == "@n8n/n8n-nodes-langchain.mcpTrigger":
            mcp_count += 1
            credentials = node.get("credentials")
            if (
                parameters.get("authentication") != "headerAuth"
                or not isinstance(credentials, Mapping)
                or not credentials
                or not isinstance(credentials.get("httpHeaderAuth"), Mapping)
            ):
                raise WorkflowAuditError("n8n_unprotected_mcp_denied")
            if nested:
                raise WorkflowAuditError("n8n_nested_mcp_denied")
        if node_type == "n8n-nodes-base.httpRequest":
            url = parameters.get("url")
            if not isinstance(url, str) or _LOOPBACK_URL.match(url) is None:
                raise WorkflowAuditError("n8n_non_loopback_http_denied")
            options = parameters.get("options")
            if not isinstance(options, Mapping) or not isinstance(options.get("timeout"), int):
                raise WorkflowAuditError("n8n_http_timeout_missing")
            if options["timeout"] > 10_000:
                raise WorkflowAuditError("n8n_http_timeout_unbounded")
        if node_type == "@n8n/n8n-nodes-langchain.toolWorkflow":
            raw = parameters.get("workflowJson")
            try:
                inline = json.loads(raw) if isinstance(raw, str) else None
            except json.JSONDecodeError as exc:
                raise WorkflowAuditError("n8n_inline_workflow_invalid") from exc
            if not isinstance(inline, Mapping):
                raise WorkflowAuditError("n8n_inline_workflow_invalid")
            nested_nodes, nested_mcp = _audit_nodes(inline.get("nodes"), nested=True)
            node_count += nested_nodes
            mcp_count += nested_mcp
    return node_count, mcp_count


def audit_export(bundle: object) -> dict[str, object]:
    if not isinstance(bundle, Mapping) or set(bundle) != {
        "schema_version",
        "export_version",
        "n8n_version",
        "workflows",
        "workflow_fingerprints",
        "catalog_fingerprint",
    }:
        raise WorkflowAuditError("n8n_export_schema_invalid")
    if (
        bundle["schema_version"] != EXPORT_SCHEMA
        or bundle["export_version"] != EXPORT_VERSION
        or bundle["n8n_version"] != N8N_VERSION
    ):
        raise WorkflowAuditError("n8n_export_version_invalid")
    workflows = bundle["workflows"]
    expected_fingerprints = bundle["workflow_fingerprints"]
    if not isinstance(workflows, list) or len(workflows) != 7:
        raise WorkflowAuditError("n8n_workflow_count_invalid")
    if not isinstance(expected_fingerprints, Mapping):
        raise WorkflowAuditError("n8n_workflow_fingerprints_invalid")

    identities: set[str] = set()
    actual_fingerprints: dict[str, str] = {}
    node_count = 0
    mcp_count = 0
    tool_names: set[str] = set()
    for workflow in workflows:
        if not isinstance(workflow, Mapping) or workflow.get("active") is not False:
            raise WorkflowAuditError("n8n_workflow_must_be_inactive")
        identity = workflow.get("id")
        if not isinstance(identity, str) or identity in identities:
            raise WorkflowAuditError("n8n_workflow_identity_invalid")
        identities.add(identity)
        settings = workflow.get("settings")
        if not isinstance(settings, Mapping):
            raise WorkflowAuditError("n8n_workflow_settings_invalid")
        for field in (
            "saveDataErrorExecution",
            "saveDataSuccessExecution",
        ):
            if settings.get(field) != "none":
                raise WorkflowAuditError("n8n_execution_payload_persistence_denied")
        if settings.get("saveExecutionProgress") is not False:
            raise WorkflowAuditError("n8n_execution_payload_persistence_denied")
        if _credential_values_present(workflow):
            raise WorkflowAuditError("n8n_credential_value_denied")
        counted_nodes, counted_mcp = _audit_nodes(workflow.get("nodes"))
        node_count += counted_nodes
        mcp_count += counted_mcp
        for node in workflow["nodes"]:
            if node.get("type") == "@n8n/n8n-nodes-langchain.toolWorkflow":
                name = node.get("parameters", {}).get("name")
                if not isinstance(name, str) or name in tool_names:
                    raise WorkflowAuditError("n8n_tool_catalog_invalid")
                tool_names.add(name)
        actual_fingerprints[identity] = fingerprint(workflow)

    if dict(expected_fingerprints) != actual_fingerprints:
        raise WorkflowAuditError("n8n_workflow_fingerprint_mismatch")
    unsigned = {key: value for key, value in bundle.items() if key != "catalog_fingerprint"}
    if bundle["catalog_fingerprint"] != fingerprint(unsigned):
        raise WorkflowAuditError("n8n_catalog_fingerprint_mismatch")
    if tool_names != {
        "secretary_stage_work_result",
        "secretary_stage_context_package",
        "secretary_consume_context_package",
    }:
        raise WorkflowAuditError("n8n_tool_catalog_invalid")
    return {
        "terminal": True,
        "workflow_count": len(workflows),
        "node_count_including_inline": node_count,
        "mcp_trigger_count": mcp_count,
        "tool_names": sorted(tool_names),
        "credential_value_count": 0,
        "unprotected_webhook_count": 0,
        "dangerous_node_count": 0,
        "automatic_retry_count": 0,
        "execution_payload_persistence_count": 0,
        "catalog_fingerprint": bundle["catalog_fingerprint"],
    }


def build_export(*, assistant_base_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    workflows = [
        build_mcp_workflow(
            work_result_only=True,
            assistant_base_url=assistant_base_url,
        ),
        build_mcp_workflow(
            context_exchange_only=True,
            assistant_base_url=assistant_base_url,
        ),
        *build_daily_workflows(assistant_base_url=assistant_base_url),
    ]
    workflow_fingerprints = {str(workflow["id"]): fingerprint(workflow) for workflow in workflows}
    unsigned: dict[str, Any] = {
        "schema_version": EXPORT_SCHEMA,
        "export_version": EXPORT_VERSION,
        "n8n_version": N8N_VERSION,
        "workflows": workflows,
        "workflow_fingerprints": workflow_fingerprints,
    }
    bundle = {**unsigned, "catalog_fingerprint": fingerprint(unsigned)}
    audit_export(bundle)
    return bundle


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest-output", type=Path)
    parser.add_argument("--assistant-base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args(argv)
    bundle = build_export(assistant_base_url=args.assistant_base_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(bundle["workflows"], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest_output = args.manifest_output or args.output.with_suffix(".manifest.json")
    manifest_output.write_text(
        json.dumps(
            {key: value for key, value in bundle.items() if key != "workflows"},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(audit_export(bundle), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
