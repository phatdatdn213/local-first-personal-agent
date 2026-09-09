from scripts.phase34_runtime_qualification import (
    N8N,
    _find_automation_result,
    _find_proposal,
    _n8n_env,
    _execute_json,
    _runtime_schedule_workflows,
    _runtime_transport_workflows,
)


def test_phase34_n8n_raw_output_ignores_bounded_trailing_cli_messages(monkeypatch) -> None:
    monkeypatch.setattr(
        "scripts.phase34_runtime_qualification._run_n8n",
        lambda *_args, **_kwargs: 'notice\n{"terminal":true}\nnon-json trailer\n',
    )
    assert _execute_json({}, "synthetic") == {"terminal": True}


def test_phase34_harness_is_bound_to_isolated_toolchain_and_safe_env(tmp_path) -> None:
    assert N8N.name == "n8n"
    assert N8N.parent.name == ".bin"
    env = _n8n_env(tmp_path / "n8n", "synthetic-key")
    assert env["N8N_USER_FOLDER"].startswith(str(tmp_path))
    assert env["N8N_DIAGNOSTICS_ENABLED"] == "false"
    assert env["N8N_TEMPLATES_ENABLED"] == "false"
    assert env["N8N_PUBLIC_API_DISABLED"] == "true"
    assert env["N8N_COMMUNITY_PACKAGES_ENABLED"] == "false"


def test_phase34_extracts_only_exact_nested_proposal() -> None:
    value = {
        "nested": [
            {
                "session_id": "synthetic-session",
                "pending_approval": {"id": "synthetic-approval"},
            }
        ]
    }
    assert _find_proposal(value) == {
        "approval_id": "synthetic-approval",
        "session_id": "synthetic-session",
    }
    assert _find_proposal({"session_id": "missing-approval"}) is None
    automation = {
        "schema_version": "secretary_automation_result.v1",
        "state": "completed",
    }
    assert _find_automation_result({"nested": [automation]}) is automation
    assert _find_automation_result({"schema_version": "unknown"}) is None


def test_phase34_runtime_copies_replace_only_schedule_trigger() -> None:
    workflows = _runtime_transport_workflows("http://127.0.0.1:18765")
    assert len(workflows) == 4
    for workflow in workflows:
        assert workflow["active"] is False
        assert workflow["meta"]["synthetic_trigger_substitution"] is True
        assert workflow["nodes"][0]["type"] == "n8n-nodes-base.executeWorkflowTrigger"
        assert workflow["nodes"][1]["type"] == "n8n-nodes-base.httpRequest"
        assert workflow["nodes"][1]["parameters"]["url"].startswith("=http://127.0.0.1:18765/")


def test_phase34_schedule_copies_keep_schedule_node_and_only_shorten_test_cron() -> None:
    workflows = _runtime_schedule_workflows("http://127.0.0.1:18765")
    assert len(workflows) == 4
    for workflow in workflows:
        assert workflow["active"] is False
        assert workflow["nodes"][0]["type"] == "n8n-nodes-base.scheduleTrigger"
        assert (
            workflow["nodes"][0]["parameters"]["rule"]["interval"][0]["expression"]
            == "*/5 * * * * *"
        )
        assert workflow["nodes"][1]["type"] == "n8n-nodes-base.httpRequest"
