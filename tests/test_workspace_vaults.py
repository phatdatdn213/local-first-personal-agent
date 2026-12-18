from pathlib import Path
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

from fastapi.testclient import TestClient

from src.config.settings import Settings
from src.core.access_profile import AccessProfile, build_route_matrix, decide_access
from src.interfaces.api import create_app
from src.services.life_journey import journey_work_day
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
    study = tmp_path.resolve() / "study"
    write(
        personal,
        "20_PROJECTS/AI_CRM/TASK_NOTES/2026-12-02_CHAM_PHIEN_01_12.md",
        "---\nstatus: Đã duyệt\n---\n# Báo cáo an toàn\n\n"
        "## Kết quả chấm phiên\n\nTổng hợp mẫu: đạt.\n\n"
        "## Quy trình\n\nPRIVATE_PERSONAL_BODY",
    )
    write(
        work,
        "10-Cong-viec/Food/BK-2026-002.md",
        '---\ntrang_thai: "Đang làm"\nbuoc_tiep_theo: "PRIVATE_CONTACT_ORDER_DETAIL"\n---\n# Brand Demo',
    )
    write(
        research,
        "00_HOME/RESEARCH_REGISTER.md",
        r"""## Thread
| ID | Tên | Câu hỏi | Stage | Confidence | Uncertainty | Cost | Cập nhật |
|---|---|---|---|---|---|---|---|
| [[20_THREADS/R-001_DEMO/QUESTION\|R-001]] | Demo | Câu hỏi nghiên cứu mẫu | EXPERIMENT | HIGH | LOW | LOW | 2026-12-01 |
""",
    )
    write(research, "20_THREADS/R-001_DEMO/QUESTION.md", "# Nghiên cứu\n\nBằng chứng mẫu.")
    review_day = date.today() + timedelta(days=2)
    write(
        study,
        "10_LEARN/CURRICULUM.md",
        "## Giai đoạn 1 — Nền tảng\n\n"
        "| LU | Tên | EM | JD | Giờ | WS | Trạng thái |\n"
        "|---|---|---|---|---|---|---|\n"
        r"| [[10_LEARN/LU-001/LU-001\|LU-001]] | Bài học mẫu | A | B | 5 | WS-01 | IN_PROGRESS |"
        "\n",
    )
    write(study, "10_LEARN/LU-001/LU-001.md", "# Bài học mẫu")
    write(
        study,
        "10_LEARN/LU-001/RETRIEVAL.md",
        f"# Tự ôn\n\n## Lịch\n\n| Mốc | Câu | Ngày | Đạt/tổng |\n"
        f"|---|---|---|---|\n| +5 | 1 | {review_day.isoformat()} | |\n",
    )
    write(study, "50_WORK_SAMPLES/WS-01_DEMO.md", "# Bài áp dụng mẫu\n\nNội dung học mẫu.")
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
        workspace_strategist_lab_root=study,
    )
    headers = {"X-API-Key": settings.api_key}
    with TestClient(create_app(settings), headers=headers) as client:
        todos = client.get("/todos", params={"status": "all"})
        notes = client.get("/notes")
        note_detail = client.get(f"/notes/{notes.json()[0]['slug']}")
        sample = next(item for item in notes.json() if item["title"] == "Bài áp dụng mẫu")
        sample_detail = client.get(f"/notes/{sample['slug']}")
        calendar = client.get("/calendar").json()
        research_page = client.post("/research-notes/search", json={})
        assert research_page.status_code == 200, research_page.text
        research_detail = client.get(f"/research-notes/{research_page.json()['items'][0]['id']}")
        capabilities = client.get("/access-capabilities").json()
        workspace = client.get("/workspace-vaults")

    assert todos.status_code == 200
    assert todos.json() == [
        {
            "id": todos.json()[0]["id"],
            "title": "BK-2026-002 · Brand Demo",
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
    assert "PRIVATE_CONTACT_ORDER_DETAIL" not in todos.text
    assert "obsidian://" not in todos.text
    assert notes.status_code == 200 and notes.json()[0]["id"] < 0
    assert note_detail.status_code == 200
    assert "PRIVATE_PERSONAL_BODY" not in note_detail.text
    assert "Tổng hợp mẫu: đạt." in note_detail.json()["content"]
    assert "Nội dung học mẫu." in sample_detail.json()["content"]
    assert any(
        event["source"] == "vault:strategist_lab" and "Bài học mẫu" in event["title"]
        for event in calendar
    )
    assert research_page.status_code == 200
    assert research_page.json()["items"][0]["id"] < 0
    assert research_detail.status_code == 200
    assert "Câu hỏi nghiên cứu mẫu" in research_detail.json()["content"]
    assert "Bằng chứng mẫu." in research_detail.json()["content"]
    assert capabilities["remote_write_capabilities"]["research_read"] is True
    assert workspace.status_code == 403
    assert read_workspace_todo_projections(work)[0]["id"] < 0
    assert read_workspace_personal_os_note_projections(personal)[0]["id"] < 0
    assert read_workspace_research_projections(research)[0]["id"] < 0


def test_workspace_todos_exclude_waiting_work_knowledge_items(tmp_path):
    work = tmp_path.resolve() / "work"
    write(
        work,
        "10-Cong-viec/Brand/BK-2026-010.md",
        '---\ntrang_thai: "Đang chờ"\nhan: 2026-12-20\n---\n# Chờ phản hồi từ brand',
    )
    write(
        work,
        "10-Cong-viec/Brand/BK-2026-011.md",
        '---\ntrang_thai: "Đang làm"\nhan: 2026-12-21\n---\n# Chuẩn bị phương án',
    )

    projected = read_workspace_todo_projections(work)

    assert [(item["title"], item["status"]) for item in projected] == [
        ("BK-2026-011 · Chuẩn bị phương án", "active")
    ]
    assert all(
        item["description"] == "Từ Work Knowledge · Đang làm · Chỉ đọc" for item in projected
    )
    calendar = read_workspace_calendar_events(
        work_knowledge=work,
        strategist_lab=None,
        timezone_name="Asia/Ho_Chi_Minh",
        days_ahead=14,
        now=datetime(2026, 12, 18, 0, tzinfo=UTC),
    )
    assert [item["title"] for item in calendar] == [
        "Chờ phản hồi từ brand",
        "Chuẩn bị phương án",
    ]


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


def test_ai_crm_report_group_moves_to_approved_local_project(tmp_path):
    from tests.test_phase23_mobile_daily_work import HEADERS, _approve, _ready, _stage

    settings, _ = _ready(tmp_path)
    root = tmp_path / "personal-os"
    settings = settings.model_copy(update={"workspace_personal_os_root": root})
    report_files = {
        "CHAM_PHIEN_01_12": "Chấm phiên mẫu",
        "BAO_CAO_TUAN_BOT": "Báo cáo tuần mẫu",
        "RUN_TEST_DEMO": "Kiểm thử mẫu",
    }
    for filename, title in report_files.items():
        write(
            root,
            f"20_PROJECTS/AI_CRM/TASK_NOTES/2026-12-01_{filename}.md",
            f"# {title}\n\n## Kết quả\n\nĐạt.\n\n## Quy trình\n\nKHONG_HIEN",
        )
    with TestClient(create_app(settings), headers=HEADERS) as client:
        assert len(client.get("/notes").json()) == 3
        preview = _stage(
            client,
            "/projects/actions",
            {
                "action": "create_project",
                "title": "Chất lượng bot AI CRM",
                "goal": "Theo dõi chất lượng",
            },
        )
        assert len(client.get("/notes").json()) == 3
        assert _approve(client, preview).status_code == 200
        (project,) = client.get("/projects").json()["items"]
        response = client.get(f"/projects/{project['id']}")
        assert response.status_code == 200
        reports = response.json()["vault_reports"]
        assert {item["title"] for item in reports} == set(report_files.values())
        assert all("Đạt." in item["content"] for item in reports)
        assert "KHONG_HIEN" not in response.text
        assert client.get("/notes").json() == []


def test_ai_crm_schedule_deduplicates_manual_todo_and_uses_verified_completion(tmp_path):
    from tests.test_phase23_mobile_daily_work import HEADERS, _approve, _ready

    settings, store = _ready(tmp_path)
    root = tmp_path / "personal-os"
    settings = settings.model_copy(update={"workspace_personal_os_root": root})
    schedule = "20_PROJECTS/AI_CRM/LICH_CHAM_PHIEN.md"
    report = "TASK_NOTES/2026-12-18_CHAM_PHIEN_17_12.md"
    todo = store.insert_todo(
        "Chấm phiên bot AI CRM ngày 17/12",
        description="Rà soát các phiên ngày 17/12/2026.",
        due_at="2026-12-18T23:59:00+07:00",
    )

    def schedule_rows(status):
        reference = f"[Báo cáo]({report})" if status == "da_cham" else ""
        write(
            root,
            schedule,
            f"""# Lịch

## Bảng theo dõi

| Mã việc | Ngày phiên | Hạn chấm | Trạng thái | Báo cáo kết quả |
|---|---|---|---|---|
| ai-crm-review-2026-12-17 | 2026-12-17 | 2026-12-18 | {status} | {reference} |
| ai-crm-review-2026-12-14 | 2026-12-14 | 2026-12-15 | can_cham | |
""",
        )

    def report_for(day):
        write(
            root,
            f"20_PROJECTS/AI_CRM/{report}",
            f"---\nscope: Chấm phiên {day}\n"
            "status: Chính thức. Đã duyệt và đã ghi kết quả.\n---\nPRIVATE_DETAIL",
        )

    schedule_rows("can_cham")
    with TestClient(create_app(settings), headers=HEADERS) as client:

        def proposals():
            response = client.get("/workspace-todo-proposals")
            assert response.status_code == 200
            assert "PRIVATE_DETAIL" not in response.text
            return response.json()

        (create,) = proposals()
        assert "14/12/2026" in str(create)
        assert _approve(client, create).status_code == 200
        assert proposals() == []
        schedule_rows("da_cham")
        report_for("2026-12-16")
        assert proposals() == []
        report_for("2026-12-17")
        (complete,) = proposals()
        assert "Hoàn thành Todo" in str(complete)
        assert proposals() == [complete]
        assert store.get_todo(todo)["completed"] == 0
        report_for("2026-12-16")
        assert _approve(client, complete).status_code == 409
        report_for("2026-12-17")
        (complete,) = proposals()
        assert _approve(client, complete).status_code == 200
        assert _approve(client, complete).status_code == 409
        assert proposals() == []
        assert store.get_todo(todo)["completed_at"]
        assert any(
            item.key == f"todo:{todo}" and item.ready for item in journey_work_day(store).items
        )


def test_main_runtime_vault_todo_approvals_create_and_update_one_journey_item(tmp_path):
    from tests.test_phase23_mobile_daily_work import HEADERS, _ready

    settings, _ = _ready(tmp_path)
    root = tmp_path / "vault"
    settings = settings.model_copy(update={"workspace_work_knowledge_root": root})
    day = "2026-12-18"
    moved = "2026-12-19"
    path = "10-Cong-viec/Brand/BK-2026-007.md"

    def note(title, due, status="Đang làm"):
        write(root, path, f'---\ntrang_thai: "{status}"\nhan: {due}\n---\n# {title}\nPRIVATE_BODY')

    note("Brand mẫu", day)
    with TestClient(create_app(settings), headers=HEADERS) as client:
        capabilities = client.get("/access-capabilities").json()
        allowed = {(row["method"], row["path"]) for row in capabilities["allowed_api_requests"]}
        assert ("GET", "/workspace-todo-proposals") in allowed
        assert ("POST", "/workspace-todo-proposals") not in allowed
        assert ("GET", "/workspace-vaults") not in allowed
        denied = client.get("/workspace-todo-proposals", headers={"X-API-Key": "invalid"})
        assert denied.status_code == 401

        def proposals():
            response = client.get("/workspace-todo-proposals")
            assert response.status_code == 200
            assert "PRIVATE_BODY" not in response.text and "obsidian://" not in response.text
            return response.json()

        def decide(item, action="approve"):
            return client.post(
                f"/approvals/{item['pending_approval']['id']}/{action}",
                headers={"X-Session-ID": item["session_id"]},
                json={},
            )

        def todos():
            return client.get("/todos").json()

        (first,) = proposals()
        with (root / path).open("a", encoding="utf-8") as source:
            source.write("\nUPDATED_PRIVATE_BODY")
        assert proposals() == [first]
        assert todos()[0]["id"] < 0
        assert decide(first, "reject").status_code == 200
        assert proposals() == []
        note("Brand mẫu mới", day)
        (second,) = proposals()
        assert decide(second).status_code == 200
        assert decide(second).status_code == 409
        (saved,) = todos()
        assert saved["id"] > 0
        assert proposals() == []
        store = client.app.state.store
        today = datetime.fromisoformat(f"{day}T12:00:00+07:00")
        (mission,) = journey_work_day(store, now=today).items
        assert mission.key == f"todo:{saved['id']}"

        note("Brand cập nhật", moved)
        (update,) = proposals()
        assert todos() == [saved]
        note("Chờ phản hồi", moved, "Đang chờ")
        assert decide(update).status_code == 409
        assert proposals() == []
        assert todos() == [saved]
        note("Brand đã phản hồi", moved)
        (update,) = proposals()
        assert decide(update).status_code == 200
        (updated,) = todos()
        assert updated["id"] == saved["id"]
        assert updated["title"] == "BK-2026-007 · Brand đã phản hồi"
        assert journey_work_day(store, now=today).items == []
        (mission,) = journey_work_day(store, now=today + timedelta(days=1)).items
        assert mission.key == f"todo:{saved['id']}"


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

        def journey_items(on_day):
            now = datetime.fromisoformat(f"{on_day}T12:00:00+07:00")
            return journey_work_day(client.app.state.store, now=now).items

        assert row()["reminder_state"] == "new"
        assert len(client.get("/todos").json()) == 1
        assert journey_items(day) == []
        first, duplicate = stage(day), stage(day)
        assert stored_todos() == []
        assert journey_items(day) == []
        assert decide(first, always_allow=True).status_code == 403
        assert decide(first).status_code == 200
        assert decide(first).status_code == 409
        assert decide(duplicate).status_code == 409
        assert row()["reminder_state"] == "scheduled"
        (saved,) = stored_todos()
        assert saved["remind_at"].startswith(f"{day}T09:00")
        assert "obsidian://open?" in saved["description"]
        (mission,) = journey_items(day)
        assert mission.key == f"todo:{saved['id']}"
        assert mission.title == "Demo"
        assert mission.required and not mission.ready

        obsolete = stage(day, "09:30")
        write(root, booking, f'---\ntrang_thai: "Đang làm"\nhan: {moved}\n---\n# Demo')
        assert decide(obsolete).status_code == 409
        assert row()["reminder_state"] == "reschedule"
        assert decide(stage(moved), "reject").status_code == 200
        assert stored_todos()[0]["remind_at"] == saved["remind_at"]
        assert journey_items(moved) == []
        assert decide(stage(moved, "10:00")).status_code == 200
        (updated,) = stored_todos()
        assert updated["id"] == saved["id"]
        assert updated["remind_at"].startswith(f"{moved}T10:00")
        assert journey_items(day) == []
        (moved_mission,) = journey_items(moved)
        assert moved_mission.key == mission.key
