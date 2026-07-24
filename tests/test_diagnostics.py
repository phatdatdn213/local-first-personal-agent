"""Read-only startup diagnostics."""

from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.diagnostics import CheckStatus, check_local_ollama, inspect_configuration


def test_static_diagnostics_do_not_initialize_data_store(tmp_path: Path):
    data_dir = tmp_path / "not-created"
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        data_dir=data_dir,
        api_auth_required=True,
        api_key="",
        scheduler_restore_pending=False,
    )

    checks = {check.name: check for check in inspect_configuration(settings)}

    assert checks["llm"].status == CheckStatus.PASS
    assert checks["data_dir"].status == CheckStatus.WARN
    assert checks["api_auth"].status == CheckStatus.WARN
    assert checks["scheduler_restore"].status == CheckStatus.PASS
    assert not data_dir.exists()


@pytest.mark.asyncio
async def test_live_check_refuses_remote_provider():
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="test-only",
        allow_remote_llm=True,
    )

    result = await check_local_ollama(settings)

    assert result.status == CheckStatus.FAIL
