from hashlib import sha256

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.interfaces.api import create_app


def test_local_workspace_reads_only_listed_notes(tmp_path):
    vault = tmp_path.resolve() / "vault"
    note = "10-Cong-viec/Food/BK-2026-001.md"
    path = vault / note
    path.parent.mkdir(parents=True)
    path.write_text("---\ntrang_thai: Đang làm\nhan: 2026-12-04\n---\n# Demo", encoding="utf-8")
    (vault / "unlisted.md").write_text("Private fixture", encoding="utf-8")
    settings = Settings(
        _env_file=None,
        llm_provider="disabled",
        scheduler_enabled=False,
        data_dir=tmp_path / "data",
        api_key="synthetic-key",
        api_auth_required=True,
        workspace_work_knowledge_root=vault,
    )
    app = create_app(settings)
    headers = {"X-API-Key": "synthetic-key"}
    route = "/workspace-vaults"
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        assert client.get(route).status_code == 401
        assert (
            client.get(route, headers={**headers, "X-Forwarded-For": "127.0.0.1"}).status_code
            == 403
        )
        response = client.get(route, headers=headers)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        row = response.json()["work_knowledge"]["groups"]["Hạn theo dõi"][0]
        assert row["title"] == "Demo"
        assert "reminder_state" not in row
        detail = {"source": "work_knowledge", "note_id": row["note_id"]}
        assert client.get(route, params=detail, headers=headers).json() == {"body": "# Demo"}
        detail["note_id"] = sha256(b"unlisted.md").hexdigest()
        assert client.get(route, params=detail, headers=headers).status_code == 404
        assert client.post(route, headers=headers).status_code == 405
    with TestClient(app, base_url="http://localhost", client=("192.0.2.20", 12345)) as client:
        assert client.get(route, headers=headers).status_code == 403
