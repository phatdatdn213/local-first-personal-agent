#!/usr/bin/env python3
"""Start the approved persistent Phase 35 n8n runtime without exposing secrets."""

from __future__ import annotations

import argparse
import os
import stat
from pathlib import Path
from typing import NoReturn, Sequence

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
N8N = REPOSITORY_ROOT.parent / ".n8n-toolchain" / "node_modules" / ".bin" / "n8n"
NODE24_BIN = Path("/opt/homebrew/opt/node@24/bin")


def _private_secret(path: Path) -> str:
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode):
        raise ValueError("phase35_secret_not_regular")
    if stat.S_IMODE(metadata.st_mode) != 0o600 or metadata.st_size > 4096:
        raise ValueError("phase35_secret_permissions_invalid")
    value = path.read_text(encoding="ascii").strip()
    if not 32 <= len(value) <= 256 or any(character.isspace() for character in value):
        raise ValueError("phase35_secret_invalid")
    return value


def build_environment(*, store: Path, encryption_key_file: Path) -> dict[str, str]:
    resolved_store = store.resolve()
    resolved_root = REPOSITORY_ROOT.resolve()
    if resolved_store != resolved_root / "data" / "n8n-production":
        raise ValueError("phase35_n8n_store_invalid")
    environment = os.environ.copy()
    environment.update(
        {
            "PATH": f"{NODE24_BIN}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "N8N_USER_FOLDER": str(resolved_store),
            "N8N_ENCRYPTION_KEY": _private_secret(encryption_key_file),
            "N8N_HOST": "127.0.0.1",
            "N8N_LISTEN_ADDRESS": "127.0.0.1",
            "N8N_PORT": "5678",
            "GENERIC_TIMEZONE": "Asia/Ho_Chi_Minh",
            "N8N_RUNNERS_BROKER_LISTEN_ADDRESS": "127.0.0.1",
            "N8N_RUNNERS_BROKER_PORT": "5679",
            "N8N_DIAGNOSTICS_ENABLED": "false",
            "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
            "N8N_TEMPLATES_ENABLED": "false",
            "N8N_PUBLIC_API_DISABLED": "true",
            "N8N_COMMUNITY_PACKAGES_ENABLED": "false",
            "N8N_RUNNERS_ENABLED": "false",
            "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true",
            "EXECUTIONS_DATA_SAVE_ON_SUCCESS": "none",
            "EXECUTIONS_DATA_SAVE_ON_ERROR": "none",
            "EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS": "false",
            "N8N_LOG_LEVEL": "warn",
            "N8N_LOG_OUTPUT": "console",
            "NODES_EXCLUDE": '["n8n-nodes-base.executeCommand","n8n-nodes-base.localFileTrigger","n8n-nodes-base.ssh","n8n-nodes-base.readWriteFile"]',
        }
    )
    return environment


def run(*, store: Path, encryption_key_file: Path) -> NoReturn:
    if not N8N.is_file():
        raise ValueError("phase35_n8n_binary_missing")
    environment = build_environment(store=store, encryption_key_file=encryption_key_file)
    os.execve(str(N8N), [str(N8N), "start"], environment)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--encryption-key-file", type=Path, required=True)
    args = parser.parse_args(argv)
    run(store=args.store, encryption_key_file=args.encryption_key_file)


if __name__ == "__main__":
    raise SystemExit(main())
