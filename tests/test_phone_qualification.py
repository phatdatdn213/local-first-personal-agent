from __future__ import annotations

from src.evaluation.phone_qualification import (
    PHONE_ADVISORY_MESSAGE,
    PHONE_QUALIFICATION_MODE,
    PHONE_TODO_COMMAND,
    PhoneQualificationRequestGate,
    PhoneRequestKind,
)


def _payload(message: object, mode: object = PHONE_QUALIFICATION_MODE) -> dict[str, object]:
    return {"message": message, "session_mode": mode}


def test_exact_browser_advisory_payload_is_accepted_once() -> None:
    gate = PhoneQualificationRequestGate()

    accepted = gate.classify(_payload(f"  {PHONE_ADVISORY_MESSAGE}  "))
    duplicate = gate.classify(_payload(PHONE_ADVISORY_MESSAGE))

    assert accepted.accepted is True
    assert accepted.request_kind is PhoneRequestKind.ADVISORY
    assert accepted.outcome_code == "advisory_accepted"
    assert duplicate.as_safe_dict() == {
        "accepted": False,
        "outcome_code": "advisory_budget_exhausted",
        "request_kind": None,
    }


def test_exact_todo_proposal_payload_is_bounded_to_two_staging_requests() -> None:
    gate = PhoneQualificationRequestGate()

    blocked_before_advisory = gate.classify(_payload(PHONE_TODO_COMMAND))
    advisory = gate.classify(_payload(PHONE_ADVISORY_MESSAGE))
    assert gate.record_advisory_terminal(completed=True) is True
    first = gate.classify(_payload(PHONE_TODO_COMMAND))
    blocked_before_reject = gate.classify(_payload(PHONE_TODO_COMMAND))
    assert gate.record_first_proposal_rejected() is True
    second = gate.classify(_payload(PHONE_TODO_COMMAND))
    third = gate.classify(_payload(PHONE_TODO_COMMAND))

    assert blocked_before_advisory.outcome_code == "advisory_terminal_required"
    assert advisory.request_kind is PhoneRequestKind.ADVISORY
    assert first.request_kind is PhoneRequestKind.PROPOSAL
    assert blocked_before_reject.outcome_code == "first_proposal_rejection_required"
    assert second.request_kind is PhoneRequestKind.PROPOSAL
    assert third.accepted is False
    assert third.outcome_code == "proposal_budget_exhausted"


def test_request_contract_rejects_mode_field_and_message_drift_separately() -> None:
    cases = (
        (None, "request_body_invalid"),
        ({"message": PHONE_ADVISORY_MESSAGE}, "request_fields_invalid"),
        (
            {
                "message": PHONE_ADVISORY_MESSAGE,
                "session_mode": PHONE_QUALIFICATION_MODE,
                "extra": "synthetic",
            },
            "request_fields_invalid",
        ),
        (_payload(PHONE_ADVISORY_MESSAGE, "public_research"), "session_mode_mismatch"),
        (_payload(123), "message_invalid"),
        (_payload("different synthetic message"), "message_mismatch"),
    )

    for payload, expected_code in cases:
        gate = PhoneQualificationRequestGate()
        decision = gate.classify(payload)
        assert decision.accepted is False
        assert decision.outcome_code == expected_code


def test_failed_or_missing_advisory_terminal_never_opens_proposal_lane() -> None:
    gate = PhoneQualificationRequestGate()

    assert gate.record_advisory_terminal(completed=True) is False
    assert gate.classify(_payload(PHONE_ADVISORY_MESSAGE)).accepted is True
    assert gate.record_advisory_terminal(completed=False) is False
    proposal = gate.classify(_payload(PHONE_TODO_COMMAND))

    assert proposal.accepted is False
    assert proposal.outcome_code == "advisory_terminal_required"
    assert gate.record_first_proposal_rejected() is False


def test_safe_status_never_contains_request_or_secret_canaries() -> None:
    gate = PhoneQualificationRequestGate()
    canaries = (
        "RAW_PROMPT_CANARY",
        "RAW_RESULT_CANARY",
        "API_KEY_CANARY",
        "SESSION_ID_CANARY",
        "TRACEBACK_CANARY",
    )

    for canary in canaries:
        gate.classify(_payload(canary))

    status = gate.safe_status()
    serialized = repr(status)
    assert status == {
        "schema_version": "phone_local_qualification.v1",
        "advisory_requests": 0,
        "advisory_terminal_completed": False,
        "proposal_requests": 0,
        "first_proposal_rejected": False,
        "rejected_requests": 5,
        "last_outcome_code": "message_mismatch",
        "raw_data_emitted": False,
    }
    for canary in canaries:
        assert canary not in serialized
