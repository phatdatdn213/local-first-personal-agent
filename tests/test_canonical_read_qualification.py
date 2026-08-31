from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.evaluation.canonical_read_qualification import (
    cleanup_temporary_root,
    load_temporary_root,
    prepare_temporary_root,
    response_identity,
    rotate_temporary_key,
    verify_unchanged,
)
from src.interfaces.api import create_app


def _headers(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


def test_synthetic_canonical_read_is_stable_and_fully_read_only(tmp_path: Path) -> None:
    root = tmp_path / "phase162"
    settings, baseline = prepare_temporary_root(root)
    assert settings.llm_configured is False
    assert len(settings.api_key) == 32
    assert all(character in "0123456789abcdef" for character in settings.api_key)

    with TestClient(create_app(settings)) as client:
        first = client.get("/todos", headers=_headers(settings.api_key))
        refreshed = client.get("/todos", headers=_headers(settings.api_key))
        mutation = client.post(
            "/chat",
            headers=_headers(settings.api_key),
            json={"message": "blocked", "session_mode": "local_assistant"},
        )
        missing = client.get("/todos")
        wrong = client.get("/todos", headers=_headers("wrong-key"))

    assert first.status_code == refreshed.status_code == 200
    assert response_identity(first.json()) == baseline.todo_identity_sha256
    assert response_identity(refreshed.json()) == baseline.todo_identity_sha256
    assert mutation.status_code == 403
    assert mutation.json()["error_code"] == "access_profile_denied"
    assert missing.status_code == wrong.status_code == 401
    assert verify_unchanged(root, baseline) == {
        "schema_version": "canonical_read_qualification.v1",
        "row_count_before": 1,
        "row_count_after": 1,
        "database_checksum_unchanged": True,
        "canonical_identity_unchanged": True,
        "qualification_write_count": 0,
        "model_call_count": 0,
        "embedding_call_count": 0,
        "cloud_call_count": 0,
        "fallback_count": 0,
        "passed": True,
    }


def test_load_and_cleanup_require_the_exact_marked_temporary_root(tmp_path: Path) -> None:
    root = tmp_path / "phase162"
    settings, baseline = prepare_temporary_root(root)
    loaded_settings, loaded_baseline = load_temporary_root(root)
    assert loaded_settings.api_key == settings.api_key
    assert loaded_baseline == baseline

    assert rotate_temporary_key(root) == 32
    rotated_settings, rotated_baseline = load_temporary_root(root)
    assert rotated_settings.api_key != settings.api_key
    assert len(rotated_settings.api_key) == 32
    assert rotated_baseline == baseline

    cleanup_temporary_root(root)
    assert not root.exists()


def test_cleanup_refuses_an_unmarked_directory(tmp_path: Path) -> None:
    root = tmp_path / "unmarked"
    root.mkdir()
    try:
        cleanup_temporary_root(root)
    except ValueError as error:
        assert str(error) == "qualification_root_marker_missing"
    else:  # pragma: no cover - fail loudly if the destructive guard regresses.
        raise AssertionError("cleanup accepted an unmarked directory")
