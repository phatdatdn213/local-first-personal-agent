"""Read-only startup diagnostics."""

from pathlib import Path

import pytest

from src.config.settings import Settings
from src.core.diagnostics import CheckStatus, check_local_ollama, inspect_configuration


class _FakeResponse:
    def __init__(self, payload: object) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> object:
        return self._payload


class _FakeAsyncClient:
    def __init__(self, payload: object) -> None:
        self._payload = payload

    async def __aenter__(self) -> "_FakeAsyncClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    async def get(self, _url: str) -> _FakeResponse:
        return _FakeResponse(self._payload)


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
    assert checks["model_baseline"].status == CheckStatus.PASS
    assert "model digest" in checks["model_baseline"].detail
    assert "source revision" in checks["model_baseline"].detail
    assert checks["data_dir"].status == CheckStatus.WARN
    assert checks["api_auth"].status == CheckStatus.WARN
    assert checks["scheduler_restore"].status == CheckStatus.PASS
    assert not data_dir.exists()


def test_static_diagnostics_warn_when_local_model_differs_from_reference_baseline(
    tmp_path: Path,
) -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="experimental-model",
        data_dir=tmp_path,
    )

    checks = {check.name: check for check in inspect_configuration(settings)}

    assert checks["model_baseline"].status == CheckStatus.WARN
    assert "experimental-model" not in checks["model_baseline"].detail
    assert "experimental-model" not in repr(checks)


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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("configured_models", "available_models"),
    [
        (("chat-model", "embed-model"), ["chat-model:latest", "embed-model:latest"]),
        (("chat-model:latest", "embed-model:latest"), ["chat-model", "embed-model"]),
    ],
)
async def test_live_check_treats_latest_as_the_implicit_ollama_tag(
    monkeypatch: pytest.MonkeyPatch,
    configured_models: tuple[str, str],
    available_models: list[str],
):
    monkeypatch.setattr(
        "src.core.diagnostics.httpx.AsyncClient",
        lambda **_kwargs: _FakeAsyncClient(
            {"data": [{"id": model_id} for model_id in available_models]}
        ),
    )
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model=configured_models[0],
        embedding_model=configured_models[1],
    )

    result = await check_local_ollama(settings)

    assert result.status == CheckStatus.PASS


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("configured_model", "available_model"),
    [
        ("chat-model:q4", "chat-model:latest"),
        ("chat-model", "chat-model:q4"),
    ],
)
async def test_live_check_still_distinguishes_non_default_ollama_tags(
    monkeypatch: pytest.MonkeyPatch,
    configured_model: str,
    available_model: str,
):
    monkeypatch.setattr(
        "src.core.diagnostics.httpx.AsyncClient",
        lambda **_kwargs: _FakeAsyncClient(
            {
                "data": [
                    {"id": available_model},
                    {"id": "embed-model:latest"},
                ]
            }
        ),
    )
    settings = Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model=configured_model,
        embedding_model="embed-model",
    )

    result = await check_local_ollama(settings)

    assert result.status == CheckStatus.WARN


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [None, [], {"data": {}}])
async def test_live_check_fails_closed_for_invalid_ollama_response_shapes(
    monkeypatch: pytest.MonkeyPatch,
    payload: object,
):
    monkeypatch.setattr(
        "src.core.diagnostics.httpx.AsyncClient",
        lambda **_kwargs: _FakeAsyncClient(payload),
    )
    settings = Settings(_env_file=None, llm_provider="ollama")

    result = await check_local_ollama(settings)

    assert result.status == CheckStatus.FAIL
