#!/usr/bin/env python3
"""Evaluate one bounded, non-secret Phase 28 activation snapshot."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from src.core.secretary_activation import (
    SecretaryActivationScope,
    SecretaryConnectionProfile,
    evaluate_secretary_activation,
)

MAX_SNAPSHOT_BYTES = 64 * 1024
_SNAPSHOT_FIELDS = {
    "profile",
    "tunnel_status",
    "app_status",
    "assistant_health_status",
    "n8n_health_status",
    "catalog_names",
}
_PROFILE_FIELDS = {
    "account_alias",
    "profile_name",
    "tunnel_id",
    "app_id",
    "organization_id",
    "workspace_id",
    "scope",
}


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise ValueError("activation_snapshot_invalid")
    return value


def _required_str(values: Mapping[str, object], field: str) -> str:
    value = values[field]
    if not isinstance(value, str):
        raise ValueError("activation_snapshot_invalid")
    return value


def evaluate_snapshot(
    snapshot: object,
    *,
    expected_profile_fingerprint: object,
) -> dict[str, object]:
    values = _mapping(snapshot)
    if set(values) != _SNAPSHOT_FIELDS:
        raise ValueError("activation_snapshot_invalid")
    profile_values = _mapping(values["profile"])
    if set(profile_values) != _PROFILE_FIELDS:
        raise ValueError("activation_snapshot_invalid")
    catalog_names = values["catalog_names"]
    if not isinstance(catalog_names, list):
        raise ValueError("activation_snapshot_invalid")
    try:
        profile = SecretaryConnectionProfile(
            account_alias=_required_str(profile_values, "account_alias"),
            profile_name=_required_str(profile_values, "profile_name"),
            tunnel_id=_required_str(profile_values, "tunnel_id"),
            app_id=_required_str(profile_values, "app_id"),
            organization_id=_required_str(profile_values, "organization_id"),
            workspace_id=_required_str(profile_values, "workspace_id"),
            scope=SecretaryActivationScope(_required_str(profile_values, "scope")),
        )
        report = evaluate_secretary_activation(
            profile,
            expected_profile_fingerprint=expected_profile_fingerprint,
            tunnel_status=_mapping(values["tunnel_status"]),
            app_status=_mapping(values["app_status"]),
            assistant_health_status=values["assistant_health_status"],
            n8n_health_status=values["n8n_health_status"],
            catalog_names=catalog_names,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("activation_snapshot_invalid") from exc
    return {
        "ready": report.ready,
        "profile_fingerprint": report.profile_fingerprint,
        "failures": list(report.failures),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--expected-profile-fingerprint", required=True)
    args = parser.parse_args(argv)
    try:
        if not args.input.is_file() or args.input.stat().st_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("activation_snapshot_invalid")
        snapshot: Any = json.loads(args.input.read_text(encoding="utf-8"))
        result = evaluate_snapshot(
            snapshot,
            expected_profile_fingerprint=args.expected_profile_fingerprint,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        result = {"ready": False, "failures": ["activation_snapshot_invalid"]}
        print(json.dumps(result, separators=(",", ":")))
        return 2
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["ready"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
