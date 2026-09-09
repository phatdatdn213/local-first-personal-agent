from __future__ import annotations

from scripts.phase34_integrated_journey import run_journey


def test_phase34_integrated_offline_journey() -> None:
    result = run_journey()
    assert result["terminal"] is True
    assert result["offline_synthetic"] is True
    assert result["work_result_preview_writes"] == 0
    assert result["work_result_canonical_writes"] == 1
    assert result["context_consumes"] == 1
    assert result["orchestrator_provider_calls"] == 1
    assert result["orchestrator_duplicate_provider_calls"] == 0
    assert result["research_canonical_writes"] == 1
    assert result["daily_secretary_result_count"] == 2
    assert result["mac_iphone_canonical_fingerprint_equal"] is True
    assert result["assistant_restart_replay_writes"] == 0
    assert result["temporary_restore_integrity"] == "ok"
    assert result["temporary_restore_foreign_key_violations"] == 0
    assert result["n8n_unprotected_webhooks"] == 0
    assert result["n8n_dangerous_nodes"] == 0
    for counter in (
        "prompt_count",
        "external_tool_call_count",
        "model_api_call_count",
        "retry_count",
        "fallback_count",
    ):
        assert result[counter] == 0
