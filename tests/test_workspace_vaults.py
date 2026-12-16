from pathlib import Path
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile, build_route_matrix, decide_access
from src.interfaces.api import create_app
from src.services.workspace_vaults import (
    read_workspace_calendar_events,
    read_workspace_personal_os_note_projections,
    read_workspace_research_projections,
    read_workspace_todo_projections,
    read_workspace_vaults,
)


def write(root: Path, path: str, content: str) -> Path:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def test_four_sources_and_refresh(tmp_path):
    personal, work, study, research = (tmp_path.resolve() / name for name in ("p", "w", "s", "r"))
    write(
        personal,
        "20_PROJECTS/AI_CRM/TASK_NOTES/2026-12-02_CHAM_PHIEN_01_12.md",
        "---\nstatus: Đang xem xét\n---\n\nNội dung chi tiết",
    )
    write(
        personal,
        "20_PROJECTS/AI_CRM/TASK_NOTES/2026-12-01_BAO_CAO_TUAN_BOT.md",
        "---\nstatus: Đã duyệt\n---\n# Báo cáo tuần bot",
    )
    write(
        personal,
        "20_PROJECTS/X/TASK_NOTES/2026-12-01_RUN_TEST_DEMO.md",
        "# Run\n\n## Kết quả tổng\n\nĐạt",
    )
    booking = "10-Cong-viec/Food/BK-2026-002.md"
    write(work, booking, '---\ntrang_thai: "Đang chờ"\nhan: 2026-12-04\n---\n# Demo')
    write(
        study,
        "10_LEARN/CURRICULUM.md",
        r"""## Giai đoạn 1 — Nền tảng

| LU | Tên | EM | JD | Giờ | WS | Trạng thái |
|---|---|---|---|---|---|---|
| LU-001 | Demo | A | B | 5 | WS-01 | DONE |
| **CAP-1** | Bài áp dụng tổng hợp | A | B | 10 | WS-08 | — |

## Giai đoạn 2 — Ứng dụng

| LU | Tên | EM | JD | Giờ | WS | Trạng thái |
|---|---|---|---|---|---|---|
| [[10_LEARN/LU-002/LU-002\|LU-002]] | Demo | A | B | 5 | WS-02 | IN_PROGRESS |
""",
    )
    write(
        study,
        "10_LEARN/LU-002/RETRIEVAL.md",
        "---\ntailnet_calendar: true\ntailnet_title: Ôn AI Strategist\n---\n"
        "## Lịch\n\n| Mốc | Câu | Ngày | Đạt/tổng |\n|---|---|---|---|\n"
        "| +5 | 1 | 04/12/2026 | 70% |\n| +30 | 1 | 29/12/2026 | |\n",
    )
    write(
        study,
        "50_WORK_SAMPLES/WS-02_DEMO.md",
        "---\nlu_id: LU-002\nws_id: WS-02\ndocument_state: DRAFT\n---\n# Audit",
    )
    write(study, "10_LEARN/LU-002/TOM_TAT.md", "# Tóm tắt")
    write(study, "10_LEARN/LU-002/CASE_CLAUDE_ONLY.md", "# Dữ kiện ẩn")
    write(
        research,
        "00_HOME/RESEARCH_REGISTER.md",
        r"""## Thread
| ID | Tên | Câu hỏi | Stage | Confidence | Uncertainty | Cost | Cập nhật |
|---|---|---|---|---|---|---|---|
| [[20_THREADS/R-001_DEMO/QUESTION\|R-001]] | Demo | Question | EXPERIMENT | — | HIGH | LOW | 2026-12-01 |
""",
    )

    def refresh():
        return read_workspace_vaults(
            personal_os=personal, work_knowledge=work, strategist_lab=study, rd_lab=research
        )

    result = refresh()
    assert all(source["status"] == "ready" for source in result.values())
    study_groups = result["strategist_lab"]["groups"]
    assert list(study_groups)[0] == "Lộ trình học"
    overview, first_unit, capstone, current = study_groups["Lộ trình học"]
    assert overview["status"] == "1/2 bài đã học · 1 bài tổng hợp · Đang học LU-002"
    assert first_unit["status"] == "Đã học xong"
    assert capstone["unit_kind"] == "capstone" and "note_id" not in capstone
    assert [unit["curriculum_stage"].split(" — ")[0] for unit in (first_unit, current)] == [
        "Giai đoạn 1",
        "Giai đoạn 2",
    ]
    assert result["personal_os"]["groups"]["Báo cáo kiểm thử"][0]["detail"] == "Đạt"
    latest_review = result["personal_os"]["groups"]["Theo dõi chất lượng bot AI CRM"][0]
    assert latest_review["title"] == "Chấm phiên bot 01/12"
    assert latest_review["status"] == "Đang xem xét"
    assert len(result["personal_os"]["groups"]["Theo dõi chất lượng bot AI CRM"]) == 1
    weekly = result["personal_os"]["groups"]["Báo cáo tuần"]
    assert [item["title"] for item in weekly] == ["Báo cáo tuần bot"]
    assert weekly[0]["status"] == "Đã duyệt"
    graded, upcoming = result["strategist_lab"]["groups"]["Lịch ôn"]
    assert graded["date"] == "2026-12-04"
    assert "reminder_key" not in graded
    assert upcoming["reminder_key"] != upcoming["note_id"]
    materials = result["strategist_lab"]["groups"]["Tài liệu · LU-002"]
    assert [item["title"] for item in materials] == ["LU-002 · Câu hỏi tự ôn", "Audit", "Tóm tắt"]
    assert materials[0]["learning_kind"] == "retrieval"
    assert materials[1]["status"] == "DRAFT"
    assert result["rd_lab"]["groups"]["Đề tài nghiên cứu"][0]["status"] == "EXPERIMENT"
    assert result["work_knowledge"]["groups"]["Hạn theo dõi"][0]["date"] == "2026-12-04"
    assert result["work_knowledge"]["groups"]["Đang làm"] == []
    waiting = result["work_knowledge"]["groups"]["Đang chờ"]
    assert [item["title"] for item in waiting] == ["Demo"]
    assert waiting[0]["status"] == "Đang chờ"
    tailnet_calendar = read_workspace_calendar_events(
        work_knowledge=work,
        strategist_lab=study,
        timezone_name="Asia/Ho_Chi_Minh",
        days_ahead=20,
        tailnet=True,
        now=datetime(2026, 12, 12, 18, tzinfo=UTC),
    )
    assert [event["title"] for event in tailnet_calendar] == ["Ôn AI Strategist"]
    assert "LU-002" not in str(tailnet_calendar)

    write(work, booking, '---\ntrang_thai: "Đang làm"\nhan:\n---\n# Demo')
    write(research, "00_HOME/RESEARCH_REGISTER.md", "# Invalid")
    latest = refresh()
    assert latest["work_knowledge"]["groups"]["Hạn theo dõi"] == []
    assert latest["work_knowledge"]["groups"]["Đang làm"][0]["status"] == "Đang làm"
    assert latest["work_knowledge"]["groups"]["Đang chờ"] == []
    assert latest["rd_lab"] == {"status": "invalid_source"}
    assert latest["personal_os"]["status"] == "ready"


def test_tailnet_projects_vaults_into_modules_without_exposing_workspace(tmp_path):
    personal = tmp_path.resolve() / "personal"
    work = tmp_path.resolve() / "work"
    research = tmp_path.resolve() / "research"
    write(
        personal,
        "20_PROJECTS/AI_CRM/TASK_NOTES/2026-12-02_CHAM_PHIEN_01_12.md",
        "---\nstatus: Đã duyệt\n---\n# Báo cáo an toàn\n\nPRIVATE_PERSONAL_BODY",
    )
    write(
        work,
        "10-Cong-viec/Food/BK-2026-002.md",
        '---\ntrang_thai: "Đang làm"\nbuoc_tiep_theo: "PRIVATE_WORK_DETAIL"\n---\n# Private title',
    )
    write(
        research,
        "00_HOME/RESEARCH_REGISTER.md",
        r"""## Thread
| ID | Tên | Câu hỏi | Stage | Confidence | Uncertainty | Cost | Cập nhật |
|---|---|---|---|---|---|---|---|
| [[20_THREADS/R-001_DEMO/QUESTION\|R-001]] | Demo | PRIVATE_RESEARCH_QUESTION | EXPERIMENT | HIGH | LOW | LOW | 2026-12-01 |
""",
    )
    settings = Settings(
        _env_file=None,
        access_profile=AccessProfile.TAILNET_WORK_WRITE,
        api_key="a" * 32,
        remote_write_backup_snapshot_id="b" * 32,
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        llm_provider="disabled",
        scheduler_enabled=False,
        workspace_personal_os_root=personal,
        workspace_work_knowledge_root=work,
        workspace_rd_lab_root=research,
    )
    headers = {"X-API-Key": settings.api_key}
    with TestClient(create_app(settings), headers=headers) as client:
        todos = client.get("/todos", params={"status": "all"})
        notes = client.get("/notes")
        note_detail = client.get(f"/notes/{notes.json()[0]['slug']}")
        research_page = client.post("/research-notes/search", json={})
        assert research_page.status_code == 200, research_page.text
        research_detail = client.get(f"/research-notes/{research_page.json()['items'][0]['id']}")
        capabilities = client.get("/access-capabilities").json()
        workspace = client.get("/workspace-vaults")

    assert todos.status_code == 200
    assert todos.json() == [
        {
            "id": todos.json()[0]["id"],
            "title": "BK-2026-002",
            "description": "Từ Work Knowledge · Đang làm · Chỉ đọc",
            "due_at": None,
            "remind_at": None,
            "completed": False,
            "archived_at": None,
            "status": "active",
            "source": "vault:work_knowledge",
            "read_only": True,
        }
    ]
    assert todos.json()[0]["id"] < 0
    assert "PRIVATE_WORK_DETAIL" not in todos.text
    assert notes.status_code == 200 and notes.json()[0]["id"] < 0
    assert note_detail.status_code == 200
    assert "PRIVATE_PERSONAL_BODY" not in note_detail.text
    assert research_page.status_code == 200
    assert research_page.json()["items"][0]["id"] < 0
    assert research_detail.status_code == 200
    assert "PRIVATE_RESEARCH_QUESTION" not in research_detail.text
    assert capabilities["remote_write_capabilities"]["research_read"] is True
    assert workspace.status_code == 403
    assert read_workspace_todo_projections(work)[0]["id"] < 0
    assert read_workspace_personal_os_note_projections(personal)[0]["id"] < 0
    assert read_workspace_research_projections(research)[0]["id"] < 0


def test_workspace_deadlines_project_as_stable_read_only_all_day_events(tmp_path):
    work = tmp_path.resolve() / "work"
    note = "10-Cong-viec/Food/BK-2026-002.md"
    write(
        work,
        note,
        '---\ntrang_thai: "Đang làm"\nhan: 2026-12-14\n---\n# Kiểm tra CRM',
    )

    def projected():
        return read_workspace_calendar_events(
            work_knowledge=work,
            strategist_lab=None,
            timezone_name="Asia/Ho_Chi_Minh",
            days_ahead=14,
            now=datetime(2026, 12, 12, 18, tzinfo=UTC),
        )

    assert projected() == [
        {
            "id": projected()[0]["id"],
            "title": "Kiểm tra CRM",
            "start_at": "2026-12-14T00:00:00+07:00",
            "end_at": "2026-12-15T00:00:00+07:00",
            "source": "vault:work_knowledge",
            "all_day": True,
        }
    ]
    stable_id = projected()[0]["id"]
    assert -(2**53 - 1) <= stable_id < 0
    write(
        work,
        note,
        '---\ntrang_thai: "Đang làm"\nhan: 2026-12-14\n---\n# Kiểm tra CRM mới',
    )
    assert projected()[0]["id"] == stable_id
    assert projected()[0]["title"] == "Kiểm tra CRM mới"


def test_calendar_api_merges_vault_projection_without_persisting_it(tmp_path):
    work = tmp_path.resolve() / "work"
    deadline = date.today() + timedelta(days=2)
    write(
        work,
        "10-Cong-viec/Food/BK-2026-003.md",
        f'---\ntrang_thai: "Đang làm"\nhan: {deadline.isoformat()}\n---\n# Hạn từ Vault',
    )
    settings = Settings(
        _env_file=None,
        access_profile=AccessProfile.LOCAL_FULL,
        api_key="synthetic-vault-calendar-key",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        llm_provider="disabled",
        scheduler_enabled=False,
        workspace_work_knowledge_root=work,
    )
    with TestClient(create_app(settings), headers={"X-API-Key": settings.api_key}) as client:
        response = client.get("/calendar", params={"days_ahead": 14})
        assert response.status_code == 200
        assert response.json() == [
            {
                "id": response.json()[0]["id"],
                "title": "Hạn từ Vault",
                "start_at": f"{deadline.isoformat()}T00:00:00+07:00",
                "end_at": f"{(deadline + timedelta(days=1)).isoformat()}T00:00:00+07:00",
                "source": "vault:work_knowledge",
                "all_day": True,
            }
        ]
        assert client.app.state.store.list_calendar_events() == []


def test_tailnet_calendar_requires_activation_and_uses_source_id_fallback(tmp_path):
    work = tmp_path.resolve() / "work"
    deadline = date.today() + timedelta(days=2)
    write(
        work,
        "10-Cong-viec/Private/BK-2026-004.md",
        f'---\ntrang_thai: "Đang làm"\nhan: {deadline.isoformat()}\n'
        'buoc_tiep_theo: "Nội dung không được phát"\n---\n# Tiêu đề nội bộ',
    )

    def settings(enabled: bool, name: str) -> Settings:
        return Settings(
            _env_file=None,
            access_profile=AccessProfile.TAILNET_WORK_WRITE,
            api_key="a" * 32,
            data_dir=tmp_path / name,
            notes_dir=tmp_path / f"{name}-notes",
            llm_provider="disabled",
            scheduler_enabled=False,
            remote_write_backup_snapshot_id="b" * 32,
            workspace_work_knowledge_root=work,
            workspace_tailnet_calendar_enabled=enabled,
        )

    with TestClient(create_app(settings(False, "off")), headers={"X-API-Key": "a" * 32}) as client:
        assert client.get("/calendar", params={"days_ahead": 14}).json() == []

    with TestClient(create_app(settings(True, "on")), headers={"X-API-Key": "a" * 32}) as client:
        response = client.get("/calendar", params={"days_ahead": 14})
        assert response.status_code == 200
        (event,) = response.json()
        assert event["title"] == "BK-2026-004 · Hạn theo dõi"
        assert event["source"] == "vault:work_knowledge"
        assert event["all_day"] is True
        assert "Nội dung không được phát" not in response.text
        assert "Tiêu đề nội bộ" not in response.text
        assert "obsidian" not in response.text.casefold()


def test_symlink_and_remote_profile_are_denied(tmp_path):
    root = tmp_path.resolve()
    target = write(root, "outside.md", "private")
    home = root / "00_HOME"
    home.mkdir()
    (home / "RESEARCH_REGISTER.md").symlink_to(target)
    result = read_workspace_vaults(
        personal_os=None, work_knowledge=None, strategist_lab=None, rd_lab=root
    )
    assert result["rd_lab"] == {"status": "unavailable"}
    assert result["personal_os"] == {"status": "not_configured"}

    matrix = build_route_matrix(root)
    for profile in AccessProfile:
        decision = decide_access(profile, matrix, method="GET", path="/workspace-vaults")
        assert decision.allowed == (profile is AccessProfile.LOCAL_FULL)


def test_workspace_route_requires_key_and_prevents_caching(tmp_path):
    root = tmp_path.resolve() / "vault"
    allowed = "20_THREADS/R-001_DEMO/QUESTION.md"
    write(root, allowed, "---\nstate: demo\n---\n# Kết quả\n\n<script>dummy</script>")
    write(root, "unlisted.md", "hidden")
    write(
        root,
        "00_HOME/RESEARCH_REGISTER.md",
        r"""## Thread
| ID | Tên | Câu hỏi | Stage | Confidence | Uncertainty | Cost | Cập nhật |
|---|---|---|---|---|---|---|---|
| [[20_THREADS/R-001_DEMO/QUESTION\|R-001]] | Demo | Question | EXPERIMENT | — | HIGH | LOW | 2026-12-01 |
""",
    )
    settings = Settings(
        _env_file=None,
        access_profile=AccessProfile.LOCAL_FULL,
        api_auth_required=True,
        api_key="synthetic-workspace-key",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        llm_provider="disabled",
        scheduler_enabled=False,
        workspace_rd_lab_root=root,
    )
    client = TestClient(create_app(settings))
    assert client.get("/workspace-vaults").status_code == 401
    response = client.get("/workspace-vaults", headers={"X-API-Key": settings.api_key})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert len(response.json()) == 4
    row = response.json()["rd_lab"]["groups"]["Đề tài nghiên cứu"][0]
    query = {"source": "rd_lab", "note_id": row["note_id"]}
    assert client.get("/workspace-vaults", params=query).status_code == 401
    headers = {"X-API-Key": settings.api_key}
    detail = client.get("/workspace-vaults", params=query, headers=headers)
    assert detail.headers["Cache-Control"] == "no-store"
    assert detail.json() == {"body": "# Kết quả\n\n<script>dummy</script>"}
    query["note_id"] = sha256(b"unlisted.md").hexdigest()
    assert client.get("/workspace-vaults", params=query, headers=headers).status_code == 404


def test_cross_vault_links_require_approved_candidate_and_canonical_runbook(tmp_path):
    real_root = tmp_path.resolve()
    personal, research = real_root / "personal", real_root / "research"
    candidate = "20_THREADS/R-001_DEMO/R-001-KC1_DEMO.md"
    evidence = "20_THREADS/R-001_DEMO/FINDING.md"
    unrelated = "20_THREADS/R-002_OTHER/OTHER.md"
    runbook = "20_PROJECTS/AI_CRM/TEST/DEMO/00_RUNBOOK_HOME.md"
    write(
        research,
        "00_HOME/RESEARCH_REGISTER.md",
        r"""## Thread
| ID | Tên | Câu hỏi | Stage | Confidence | Uncertainty | Cost | Cập nhật |
|---|---|---|---|---|---|---|---|
| [[20_THREADS/R-001_DEMO/R-001-KC1_DEMO\|R-001]] | Demo | Question | KNOWLEDGE_CANDIDATE | — | HIGH | LOW | 2026-12-01 |
""",
    )
    write(
        research,
        candidate,
        "---\ncandidate_id: R-001-KC1\npromotion_status: APPROVED\n---\n# Hồ sơ duyệt",
    )
    write(research, evidence, "# Bằng chứng")
    write(research, unrelated, "# Không liên quan")
    write(
        personal,
        runbook,
        f"---\ncanonical: true\npromoted_from: R-001-KC1\n---\n# Quy trình\n\n`RD_LAB/{evidence}` · `RD_LAB/{unrelated}`",
    )
    settings = Settings(
        _env_file=None,
        api_key="demo",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        llm_provider="disabled",
        scheduler_enabled=False,
        workspace_personal_os_root=personal,
        workspace_rd_lab_root=research,
    )
    client = TestClient(create_app(settings), headers={"X-API-Key": settings.api_key})

    def read(source, path):
        return client.get(
            "/workspace-vaults",
            params={
                "source": source,
                "note_id": sha256(path.encode()).hexdigest(),
            },
        )

    snapshot = client.get("/workspace-vaults").json()
    references = snapshot["personal_os"]["groups"]["Bằng chứng từ RD_LAB"]
    assert [row["title"] for row in references] == ["Hồ sơ duyệt", "Bằng chứng"]
    assert all(row["note_source"] == "rd_lab" for row in references)
    adopted = snapshot["rd_lab"]["groups"]["Đã áp dụng trong Personal OS"]
    assert adopted[0]["note_source"] == "personal_os"
    assert read("personal_os", runbook).json()["body"].startswith("# Quy trình")
    assert read("rd_lab", evidence).json()["body"] == "# Bằng chứng"
    assert read("rd_lab", unrelated).status_code == 404
    write(research, candidate, "---\ncandidate_id: R-001-KC1\npromotion_status: DRAFT\n---\n# Nháp")
    assert read("personal_os", runbook).status_code == 404
    assert read("rd_lab", evidence).status_code == 404
    assert (
        "Đã áp dụng trong Personal OS"
        not in client.get("/workspace-vaults").json()["rd_lab"]["groups"]
    )


def test_vault_reminder_create_and_reschedule_are_approved_once(tmp_path):
    root = tmp_path.resolve() / "work"
    booking = "10-Cong-viec/Food/BK-2026-001.md"
    day = (date.today() + timedelta(days=10)).isoformat()
    moved = (date.today() + timedelta(days=11)).isoformat()
    write(root, booking, f'---\ntrang_thai: "Đang làm"\nhan: {day}\n---\n# Demo')
    settings = Settings(
        _env_file=None,
        api_key="synthetic-vault-reminder-key",
        data_dir=tmp_path / "data",
        notes_dir=tmp_path / "notes",
        approval_grants_path=tmp_path / "approvals.json",
        llm_provider="disabled",
        scheduler_enabled=False,
        workspace_work_knowledge_root=root,
        workspace_reminders_enabled=True,
    )
    with TestClient(create_app(settings), headers={"X-API-Key": settings.api_key}) as client:

        def row():
            return client.get("/workspace-vaults").json()["work_knowledge"]["groups"][
                "Hạn theo dõi"
            ][0]

        def stage(on_day, time="09:00"):
            response = client.post(
                "/workspace-vaults/reminders",
                json={
                    "source": "work_knowledge",
                    "key": row()["reminder_key"],
                    "day": on_day,
                    "time": time,
                },
            )
            assert response.status_code == 200
            return response.json()

        def decide(proposal, action="approve", **body):
            return client.post(
                f"/approvals/{proposal['pending_approval']['id']}/{action}",
                headers={"X-Session-ID": proposal["session_id"]},
                json=body,
            )

        def stored_todos():
            return [item for item in client.get("/todos").json() if item["id"] > 0]

        assert row()["reminder_state"] == "new"
        first, duplicate = stage(day), stage(day)
        assert stored_todos() == []
        assert decide(first, always_allow=True).status_code == 403
        assert decide(first).status_code == 200
        assert decide(first).status_code == 409
        assert decide(duplicate).status_code == 409
        assert row()["reminder_state"] == "scheduled"
        (saved,) = stored_todos()
        assert saved["remind_at"].startswith(f"{day}T09:00")
        assert "obsidian://open?" in saved["description"]

        obsolete = stage(day, "09:30")
        write(root, booking, f'---\ntrang_thai: "Đang làm"\nhan: {moved}\n---\n# Demo')
        assert decide(obsolete).status_code == 409
        assert row()["reminder_state"] == "reschedule"
        assert decide(stage(moved), "reject").status_code == 200
        assert stored_todos()[0]["remind_at"] == saved["remind_at"]
        assert decide(stage(moved, "10:00")).status_code == 200
        (updated,) = stored_todos()
        assert updated["id"] == saved["id"]
        assert updated["remind_at"].startswith(f"{moved}T10:00")
