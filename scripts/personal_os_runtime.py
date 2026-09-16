#!/usr/bin/env python3
"""Stable LaunchAgent entrypoint: parse authorization flags and dispatch only."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from src.integrations.personal_os_runtime import (
    backup_runtime,
    component,
    provision,
    run_supervisor,
    runtime_status,
    start_runtime,
    stop_runtime,
)


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "provision",
            "backup",
            "start",
            "stop",
            "status",
            "supervise",
            "assistant",
            "n8n",
            "facade",
        ],
    )
    parser.add_argument("--approve-lifecycle", action="store_true")
    parser.add_argument("--expected-owner-stamp")
    parser.add_argument("--approve-backup", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command in {"provision", "start", "stop"} and not args.approve_lifecycle:
        parser.error("explicit --approve-lifecycle required")
    if args.command == "backup":
        if not args.approve_backup or args.output is None:
            parser.error("backup requires --approve-backup and --output")
        print(json.dumps(backup_runtime(args.output)))
    elif args.command == "status":
        print(json.dumps(runtime_status()))
    elif args.command == "stop":
        stop_runtime(args.expected_owner_stamp)
    elif args.command == "provision":
        provision()
    elif args.command == "start":
        print(json.dumps(start_runtime()))
    elif args.command == "supervise":
        if not run_supervisor():
            raise SystemExit(1)
    else:
        component(args.command)


if __name__ == "__main__":
    main()
