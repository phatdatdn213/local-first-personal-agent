#!/usr/bin/env python3
"""Generate one inactive synthetic driver for the event-triggered Phase 33 workflow."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def build_driver(*, event_id: str, execution_id: str) -> dict[str, object]:
    for value in (event_id, execution_id):
        if len(value) != 32 or any(character not in "0123456789abcdef" for character in value):
            raise ValueError("phase34_driver_id_invalid")
    manual = {
        "parameters": {},
        "id": "phase34-driver-manual",
        "name": "Synthetic Manual Trigger",
        "type": "n8n-nodes-base.manualTrigger",
        "typeVersion": 1,
        "position": [0, 0],
    }
    fields = {
        "parameters": {
            "assignments": {
                "assignments": [
                    {"id": "event", "name": "event_id", "type": "string", "value": event_id},
                    {
                        "id": "execution",
                        "name": "execution_id",
                        "type": "string",
                        "value": execution_id,
                    },
                    {
                        "id": "occurred",
                        "name": "occurred_at",
                        "type": "string",
                        "value": "2026-09-08T12:00:00+07:00",
                    },
                ]
            },
            "options": {},
        },
        "id": "phase34-driver-fields",
        "name": "Bounded Synthetic Event",
        "type": "n8n-nodes-base.set",
        "typeVersion": 3.4,
        "position": [250, 0],
    }
    execute = {
        "parameters": {
            "source": "database",
            "workflowId": {
                "__rl": True,
                "mode": "id",
                "value": "phase33-work_result_capture",
            },
            "mode": "once",
            "options": {"waitForSubWorkflow": True},
        },
        "id": "phase34-driver-execute",
        "name": "Call Exact Phase 33 Workflow",
        "type": "n8n-nodes-base.executeWorkflow",
        "typeVersion": 1.3,
        "position": [500, 0],
    }
    return {
        "id": f"phase34-driver-{event_id}",
        "name": "Phase 34 - Synthetic Event Driver (inactive)",
        "nodes": [manual, fields, execute],
        "connections": {
            manual["name"]: {"main": [[{"node": fields["name"], "type": "main", "index": 0}]]},
            fields["name"]: {"main": [[{"node": execute["name"], "type": "main", "index": 0}]]},
        },
        "active": False,
        "settings": {
            "executionOrder": "v1",
            "saveDataErrorExecution": "none",
            "saveDataSuccessExecution": "none",
            "saveExecutionProgress": False,
            "saveManualExecutions": False,
        },
        "meta": {
            "phase": "34",
            "synthetic": True,
            "authority": "input_transport_only",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event-id", required=True)
    parser.add_argument("--execution-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(
            [build_driver(event_id=args.event_id, execution_id=args.execution_id)],
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
