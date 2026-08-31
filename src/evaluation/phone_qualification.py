"""Fail-closed request contract for the Phase 15.4 phone qualification."""

from __future__ import annotations

import hmac
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

PHONE_QUALIFICATION_SCHEMA = "phone_local_qualification.v1"
PHONE_QUALIFICATION_MODE = "local_assistant"
PHONE_ADVISORY_MESSAGE = "Phase 15.4 synthetic check: reply with the number four only."
PHONE_TODO_COMMAND = "Thêm todo Phase 15.4 synthetic approval"
_EXPECTED_BODY_KEYS = frozenset({"message", "session_mode"})


class PhoneRequestKind(StrEnum):
    ADVISORY = "advisory"
    PROPOSAL = "proposal"


@dataclass(frozen=True)
class PhoneRequestDecision:
    accepted: bool
    outcome_code: str
    request_kind: PhoneRequestKind | None = None

    def as_safe_dict(self) -> dict[str, object]:
        return {
            "accepted": self.accepted,
            "outcome_code": self.outcome_code,
            "request_kind": self.request_kind,
        }


class PhoneQualificationRequestGate:
    """Allow only the three synthetic chat payloads needed by Phase 15.4.

    The gate never retains messages, request bodies, session IDs, credentials,
    or model output. It records only bounded counters and safe outcome codes.
    """

    def __init__(self) -> None:
        self._advisory_requests = 0
        self._advisory_terminal_completed = False
        self._proposal_requests = 0
        self._first_proposal_rejected = False
        self._rejected_requests = 0
        self._last_outcome_code = "not_started"

    @staticmethod
    def _normalized_message(value: str) -> str:
        return unicodedata.normalize("NFC", value.strip())

    @staticmethod
    def _matches(value: str, expected: str) -> bool:
        return hmac.compare_digest(value.encode("utf-8"), expected.encode("utf-8"))

    def classify(self, payload: object) -> PhoneRequestDecision:
        if not isinstance(payload, Mapping):
            return self._reject("request_body_invalid")
        if frozenset(payload.keys()) != _EXPECTED_BODY_KEYS:
            return self._reject("request_fields_invalid")

        mode = payload.get("session_mode")
        message = payload.get("message")
        if not isinstance(mode, str) or mode != PHONE_QUALIFICATION_MODE:
            return self._reject("session_mode_mismatch")
        if not isinstance(message, str):
            return self._reject("message_invalid")

        normalized = self._normalized_message(message)
        if self._matches(normalized, PHONE_ADVISORY_MESSAGE):
            if self._advisory_requests >= 1:
                return self._reject("advisory_budget_exhausted")
            self._advisory_requests += 1
            return self._accept(PhoneRequestKind.ADVISORY)

        if self._matches(normalized, PHONE_TODO_COMMAND):
            if not self._advisory_terminal_completed:
                return self._reject("advisory_terminal_required")
            if self._proposal_requests >= 2:
                return self._reject("proposal_budget_exhausted")
            if self._proposal_requests == 1 and not self._first_proposal_rejected:
                return self._reject("first_proposal_rejection_required")
            self._proposal_requests += 1
            return self._accept(PhoneRequestKind.PROPOSAL)

        return self._reject("message_mismatch")

    def record_advisory_terminal(self, *, completed: bool) -> bool:
        if self._advisory_requests != 1 or self._advisory_terminal_completed:
            self._last_outcome_code = "advisory_terminal_transition_invalid"
            return False
        if not completed:
            self._last_outcome_code = "advisory_terminal_not_completed"
            return False
        self._advisory_terminal_completed = True
        self._last_outcome_code = "advisory_terminal_completed"
        return True

    def record_first_proposal_rejected(self) -> bool:
        if self._proposal_requests != 1 or self._first_proposal_rejected:
            self._last_outcome_code = "proposal_rejection_transition_invalid"
            return False
        self._first_proposal_rejected = True
        self._last_outcome_code = "first_proposal_rejected"
        return True

    def _accept(self, request_kind: PhoneRequestKind) -> PhoneRequestDecision:
        self._last_outcome_code = f"{request_kind.value}_accepted"
        return PhoneRequestDecision(
            accepted=True,
            outcome_code=self._last_outcome_code,
            request_kind=request_kind,
        )

    def _reject(self, outcome_code: str) -> PhoneRequestDecision:
        self._rejected_requests += 1
        self._last_outcome_code = outcome_code
        return PhoneRequestDecision(accepted=False, outcome_code=outcome_code)

    def safe_status(self) -> dict[str, Any]:
        return {
            "schema_version": PHONE_QUALIFICATION_SCHEMA,
            "advisory_requests": self._advisory_requests,
            "advisory_terminal_completed": self._advisory_terminal_completed,
            "proposal_requests": self._proposal_requests,
            "first_proposal_rejected": self._first_proposal_rejected,
            "rejected_requests": self._rejected_requests,
            "last_outcome_code": self._last_outcome_code,
            "raw_data_emitted": False,
        }
