from __future__ import annotations

import stat
from pathlib import Path

import pytest

from scripts.phase35_n8n_runtime import REPOSITORY_ROOT, build_environment


def _secret(path: Path) -> Path:
    path.write_text("a" * 64 + "\n", encoding="ascii")
    path.chmod(0o600)
    return path


def test_phase35_runtime_is_loopback_persistent_and_fail_closed(tmp_path: Path) -> None:
    environment = build_environment(
        store=REPOSITORY_ROOT / "data" / "n8n-production",
        encryption_key_file=_secret(tmp_path / "key"),
    )

    assert environment["N8N_HOST"] == "127.0.0.1"
    assert environment["N8N_LISTEN_ADDRESS"] == "127.0.0.1"
    assert environment["N8N_USER_FOLDER"] == str(
        (REPOSITORY_ROOT / "data" / "n8n-production").resolve()
    )
    assert environment["GENERIC_TIMEZONE"] == "Asia/Ho_Chi_Minh"
    assert environment["N8N_ENCRYPTION_KEY"] == "a" * 64
    assert environment["N8N_DIAGNOSTICS_ENABLED"] == "false"
    assert environment["N8N_PUBLIC_API_DISABLED"] == "true"
    assert environment["N8N_COMMUNITY_PACKAGES_ENABLED"] == "false"
    assert environment["N8N_RUNNERS_ENABLED"] == "false"
    assert environment["EXECUTIONS_DATA_SAVE_ON_SUCCESS"] == "none"
    assert environment["EXECUTIONS_DATA_SAVE_ON_ERROR"] == "none"


def test_phase35_runtime_rejects_wrong_store_and_non_private_secret(tmp_path: Path) -> None:
    secret = _secret(tmp_path / "key")
    with pytest.raises(ValueError, match="phase35_n8n_store_invalid"):
        build_environment(store=tmp_path / "store", encryption_key_file=secret)

    secret.chmod(0o644)
    with pytest.raises(ValueError, match="phase35_secret_permissions_invalid"):
        build_environment(
            store=REPOSITORY_ROOT / "data" / "n8n-production",
            encryption_key_file=secret,
        )
    assert stat.S_IMODE(secret.stat().st_mode) == 0o644
