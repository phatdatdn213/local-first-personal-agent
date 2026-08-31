"""HTTP boundary tests for bounded local knowledge search."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.types import DataClassification, ToolResult
from src.interfaces.api import create_app
from src.memory.store import DataStore
from src.services.knowledge_search import (
    LOCAL_EMBEDDING_BASE_URL,
    LOCAL_EMBEDDING_MODEL,
    KnowledgeSearchService,
)


class FakeSemanticSearch:
    model_id = LOCAL_EMBEDDING_MODEL
    base_url = LOCAL_EMBEDDING_BASE_URL

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def search(self, query: str, limit: int):
        self.calls += 1
        if self.fail:
            raise RuntimeError("PRIVATE_SEMANTIC_DETAIL")
        return []


class FakeFileSearch:
    async def execute(self, **kwargs) -> ToolResult:
        output = json.dumps(
            {
                "read_file_args": {"path": "guide.txt", "root_index": 1},
                "match_text": "root[1]/guide.txt:2: api-canary untrusted content",
            },
            separators=(",", ":"),
        )
        return ToolResult(
            success=True,
            output=output,
            classification=DataClassification.LOCAL_ONLY,
        )


def _settings(tmp_path: Path, *, api_key: str = "knowledge-key") -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="disabled",
        data_dir=tmp_path / "app-data",
        notes_dir=tmp_path / "app-notes",
        read_file_roots=str(tmp_path),
        approval_grants_path=tmp_path / "approvals.json",
        scheduler_receipts_path=tmp_path / "scheduler.json",
        scheduler_enabled=False,
        api_key=api_key,
        api_auth_required=False,
    )


def _service(tmp_path: Path, *, semantic_fail: bool = False) -> KnowledgeSearchService:
    store = DataStore(tmp_path / "service-data")
    store.initialize()
    return KnowledgeSearchService(
        store,
        notes_dir=tmp_path / "notes",
        allowed_roots=[tmp_path],
        semantic_search=FakeSemanticSearch(fail=semantic_fail),
        file_search=FakeFileSearch(),
    )


def test_knowledge_search_requires_exact_private_api_key(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        knowledge_search_service=_service(tmp_path),
    )
    with TestClient(app) as client:
        missing = client.post("/knowledge-search", json={"query": "api-canary"})
        wrong = client.post(
            "/knowledge-search",
            headers={"X-API-Key": "wrong"},
            json={"query": "api-canary"},
        )
        accepted = client.post(
            "/knowledge-search",
            headers={"X-API-Key": "knowledge-key"},
            json={"query": "api-canary"},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert accepted.status_code == 200
    assert accepted.headers["cache-control"] == "no-store"


def test_knowledge_search_defaults_to_literal_and_exposes_safe_labels(
    tmp_path: Path,
) -> None:
    app = create_app(
        _settings(tmp_path),
        knowledge_search_service=_service(tmp_path),
    )
    with TestClient(app) as client:
        response = client.post(
            "/knowledge-search",
            headers={"X-API-Key": "knowledge-key"},
            json={"query": "api-canary", "max_results": 3},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "literal"
    assert payload["status"] == "completed"
    assert payload["items"] == [
        {
            "source": "allowed_file",
            "source_label": "File thuộc allowlist",
            "match_type": "literal",
            "title": "guide.txt",
            "excerpt": "api-canary untrusted content",
            "reference": "root[1]/guide.txt:2",
            "score": None,
        }
    ]
    assert payload["lanes"]["semantic_memory"]["status"] == "not_requested"
    assert "/Users/" not in response.text


def test_semantic_lane_failure_is_a_safe_terminal_response(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        knowledge_search_service=_service(tmp_path, semantic_fail=True),
    )
    with TestClient(app) as client:
        response = client.post(
            "/knowledge-search",
            headers={"X-API-Key": "knowledge-key"},
            json={"query": "semantic canary", "mode": "semantic_memory"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["lanes"]["semantic_memory"]["error_code"] == ("semantic_memory_failed")
    assert "PRIVATE_SEMANTIC_DETAIL" not in response.text


def test_knowledge_search_validation_never_echoes_query(tmp_path: Path) -> None:
    sentinel = "PRIVATE_KNOWLEDGE_QUERY"
    app = create_app(
        _settings(tmp_path),
        knowledge_search_service=_service(tmp_path),
    )
    with TestClient(app) as client:
        response = client.post(
            "/knowledge-search",
            headers={"X-API-Key": "knowledge-key"},
            json={"query": sentinel * 20, "mode": "literal"},
        )

    assert response.status_code == 422
    assert sentinel not in response.text


def test_dashboard_exposes_explicit_local_knowledge_modes(tmp_path: Path) -> None:
    app = create_app(
        _settings(tmp_path),
        knowledge_search_service=_service(tmp_path),
    )
    with TestClient(app) as client:
        dashboard = client.get("/dashboard").text

    assert 'data-panel="knowledge-search"' in dashboard
    assert 'id="knowledgeSearchForm"' in dashboard
    assert 'id="knowledgeSearchQuery"' in dashboard
    assert 'id="knowledgeSearchMode"' in dashboard
    assert 'value="literal" selected' in dashboard
    assert 'value="semantic_memory"' in dashboard
    assert 'value="combined"' in dashboard
    assert 'id="knowledgeSearchResults"' in dashboard
