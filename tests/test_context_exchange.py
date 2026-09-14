from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from src.core.context_exchange import (
    ContextDataClass,
    ContextEgressDecision,
    canonical_context_classification,
    context_egress_decision,
)
from src.services.context_exchange import (
    CONTEXT_PACKAGE_SCHEMA,
    CONTEXT_RECEIPT_SCHEMA,
    ContextExchangeError,
    ContextExchangeService,
    ContextSourceSnapshot,
)


def _snapshot(
    source_id: str,
    classification: ContextDataClass,
    *,
    revision: str = "revision-1",
    fingerprint: str = "a" * 64,
    title: str = "Synthetic title",
) -> ContextSourceSnapshot:
    source_type = source_id.split(":", 1)[0]
    fields: dict[str, Any]
    if source_type == "todo":
        fields = {
            "title": title,
            "description": "Synthetic details",
            "due_at": None,
            "status": "active",
        }
    elif source_type == "project":
        fields = {
            "title": title,
            "goal": "Synthetic goal",
            "description": "Synthetic details",
            "status": "active",
            "due_at": None,
        }
    else:
        fields = {
            "title": title,
            "content": "Synthetic bounded content",
            "tags": ["synthetic"],
        }
    return ContextSourceSnapshot(
        source_id=source_id,
        source_type=source_type,
        revision=revision,
        fingerprint=fingerprint,
        classification=classification,
        provenance={
            "canonical_owner": "assistant_backend",
            "classification_source": "trusted_local_rule",
            "source_type": source_type,
        },
        fields=fields,
    )


class MutableResolver:
    def __init__(self, *snapshots: ContextSourceSnapshot) -> None:
        self.values = {snapshot.source_id: snapshot for snapshot in snapshots}
        self.read_count = 0

    def read(self, source_id: str) -> ContextSourceSnapshot | None:
        self.read_count += 1
        return self.values.get(source_id)


def _stage(
    service: ContextExchangeService,
    request_id: str,
    *,
    source_id: str = "todo:1",
    fields: list[str] | None = None,
    caller_data_class: str | None = "public",
):
    return service.stage(
        client_request_id=request_id,
        source_id=source_id,
        purpose="Use the selected fields to prepare a synthetic answer",
        requested_fields=fields or ["title", "description"],
        destination="chatgpt",
        caller_data_class=caller_data_class,
    )


def _field(proposal: Any, label: str) -> str:
    fields = proposal.pending_approval["presentation"]["fields"]
    return next(item["value"] for item in fields if item["label"] == label)


def test_classification_and_egress_policy_are_backend_owned() -> None:
    assert canonical_context_classification("todo") is ContextDataClass.PERSONAL
    assert canonical_context_classification("project") is ContextDataClass.LOCAL_ONLY
    assert (
        canonical_context_classification("project", stored_data_class="personal")
        is ContextDataClass.PERSONAL
    )
    assert (
        canonical_context_classification("project", stored_data_class="company")
        is ContextDataClass.COMPANY
    )
    assert (
        canonical_context_classification("note", provenance_source="public_research")
        is ContextDataClass.PUBLIC
    )
    assert (
        canonical_context_classification("note", provenance_source="manual")
        is ContextDataClass.LOCAL_ONLY
    )
    assert context_egress_decision(ContextDataClass.LOCAL_ONLY) is ContextEgressDecision.DENIED
    assert context_egress_decision(ContextDataClass.COMPANY) is ContextEgressDecision.DENIED
    for value in (
        ContextDataClass.PERSONAL,
        ContextDataClass.PUBLIC,
    ):
        assert context_egress_decision(value) is ContextEgressDecision.APPROVAL_REQUIRED


def test_preview_reject_approve_once_consume_and_replay() -> None:
    resolver = MutableResolver(_snapshot("todo:1", ContextDataClass.PERSONAL))
    service = ContextExchangeService(resolver)

    rejected = _stage(service, "1" * 32)
    assert _field(rejected, "Phân loại backend") == "personal"
    assert _field(rejected, "Nhãn caller (chỉ tham khảo)") == "public"
    assert _field(rejected, "Đích") == "ChatGPT qua Secretary/n8n"
    assert _field(rejected, "Chia sẻ: title") == "Synthetic title"
    assert rejected.pending_approval["allow_always"] is False
    assert service.reject(
        session_id=rejected.session_id,
        action_id=rejected.pending_approval["id"],
    ).finished
    with pytest.raises(ContextExchangeError, match="^context_receipt_not_approved$"):
        service.consume(
            client_request_id="1" * 32,
            expected_package_fingerprint=_field(rejected, "Fingerprint package"),
        )

    approved = _stage(service, "2" * 32)
    package_fingerprint = _field(approved, "Fingerprint package")
    with pytest.raises(ContextExchangeError, match="^context_always_allow_denied$"):
        service.approve(
            session_id=approved.session_id,
            action_id=approved.pending_approval["id"],
            always_allow=True,
        )
    service.approve(
        session_id=approved.session_id,
        action_id=approved.pending_approval["id"],
        always_allow=False,
    )
    receipt = service.consume(
        client_request_id="2" * 32,
        expected_package_fingerprint=package_fingerprint,
    )

    assert receipt["schema_version"] == CONTEXT_RECEIPT_SCHEMA
    assert receipt["package"]["schema_version"] == CONTEXT_PACKAGE_SCHEMA
    assert receipt["package"]["classification"] == "personal"
    assert receipt["package"]["fields"] == {
        "title": "Synthetic title",
        "description": "Synthetic details",
    }
    assert receipt["package"]["egress_manifest"]["authorization"] == "one_shot_receipt"
    assert "file_path" not in str(receipt).lower()
    assert "/users/" not in str(receipt).lower()
    with pytest.raises(ContextExchangeError, match="^context_receipt_replayed$"):
        service.consume(
            client_request_id="2" * 32,
            expected_package_fingerprint=package_fingerprint,
        )
    with pytest.raises(ContextExchangeError, match="^context_request_replayed$"):
        _stage(service, "2" * 32)


def test_unknown_local_only_sensitive_and_path_sources_fail_before_preview() -> None:
    local = _snapshot("note:private", ContextDataClass.LOCAL_ONLY)
    secret = replace(
        _snapshot("todo:2", ContextDataClass.PERSONAL),
        fields={
            "title": "Synthetic title",
            "description": "api_key=must-not-egress",
            "due_at": None,
            "status": "active",
        },
    )
    path = replace(
        _snapshot("todo:3", ContextDataClass.PERSONAL),
        fields={
            "title": "Synthetic title",
            "description": "Stored at /Users/example/private.txt",
            "due_at": None,
            "status": "active",
        },
    )
    service = ContextExchangeService(MutableResolver(local, secret, path))

    with pytest.raises(ContextExchangeError, match="^context_source_not_found$"):
        _stage(service, "3" * 32, source_id="todo:99")
    with pytest.raises(ContextExchangeError, match="^context_local_only_egress_denied$"):
        _stage(
            service,
            "4" * 32,
            source_id="note:private",
            fields=["title"],
            caller_data_class="public",
        )
    with pytest.raises(ContextExchangeError, match="^context_sensitive_content_denied$"):
        _stage(service, "5" * 32, source_id="todo:2")
    with pytest.raises(ContextExchangeError, match="^context_filesystem_path_denied$"):
        _stage(service, "6" * 32, source_id="todo:3")
    assert service.list_pending() == ()


@pytest.mark.parametrize(
    "payload",
    [
        "AKIAABCDEFGHIJKLMNOP",
        "ghp_abcdefghijklmnopqrstuvwxyzABCDEFGHIJ",
        "sk-proj-abcdefghijklmnopqrstuvwxyz012345",
        "Bearer abcdefghijklmnopqrstuvwxyz012345",
        "eyJabcdefgh.ijklmnop.qrstuvwx",
        "https://operator:credential@example.invalid/resource",
    ],
)
def test_common_raw_credential_shapes_fail_before_preview(payload: str) -> None:
    source = replace(
        _snapshot("todo:7", ContextDataClass.PERSONAL),
        fields={
            "title": "Synthetic title",
            "description": payload,
            "due_at": None,
            "status": "active",
        },
    )
    service = ContextExchangeService(MutableResolver(source))

    with pytest.raises(ContextExchangeError, match="^context_sensitive_content_denied$"):
        _stage(service, "d" * 32, source_id="todo:7")
    assert service.list_pending() == ()


@pytest.mark.parametrize(
    ("payload", "error_code"),
    [
        ("Visible\u202esecret", "context_unsafe_text_denied"),
        ("Hidden\u200bseparator", "context_unsafe_text_denied"),
        ("Stored at /Volumes/Private/context.txt", "context_filesystem_path_denied"),
        (r"Stored at \\server\share\context.txt", "context_filesystem_path_denied"),
    ],
)
def test_deceptive_text_and_additional_absolute_paths_fail_before_preview(
    payload: str,
    error_code: str,
) -> None:
    source = replace(
        _snapshot("todo:8", ContextDataClass.PERSONAL),
        fields={
            "title": "Synthetic title",
            "description": payload,
            "due_at": None,
            "status": "active",
        },
    )
    service = ContextExchangeService(MutableResolver(source))

    with pytest.raises(ContextExchangeError, match=f"^{error_code}$"):
        _stage(service, "e" * 32, source_id="todo:8")
    assert service.list_pending() == ()


def test_stale_revision_classification_change_and_altered_package_fail_closed() -> None:
    original = _snapshot("project:1", ContextDataClass.PERSONAL)
    resolver = MutableResolver(original)
    service = ContextExchangeService(resolver)

    stale = _stage(
        service,
        "7" * 32,
        source_id="project:1",
        fields=["title", "goal"],
    )
    resolver.values["project:1"] = replace(
        original,
        revision="revision-2",
        fingerprint="b" * 64,
    )
    with pytest.raises(ContextExchangeError, match="^context_source_stale$"):
        service.approve(
            session_id=stale.session_id,
            action_id=stale.pending_approval["id"],
            always_allow=False,
        )

    resolver.values["project:1"] = original
    changed = _stage(
        service,
        "8" * 32,
        source_id="project:1",
        fields=["title"],
    )
    resolver.values["project:1"] = replace(
        original,
        classification=ContextDataClass.LOCAL_ONLY,
        fingerprint="c" * 64,
    )
    with pytest.raises(ContextExchangeError, match="^context_classification_changed$"):
        service.approve(
            session_id=changed.session_id,
            action_id=changed.pending_approval["id"],
            always_allow=False,
        )

    resolver.values["project:1"] = original
    altered = _stage(
        service,
        "9" * 32,
        source_id="project:1",
        fields=["title"],
    )
    service.approve(
        session_id=altered.session_id,
        action_id=altered.pending_approval["id"],
        always_allow=False,
    )
    with pytest.raises(ContextExchangeError, match="^context_package_altered$"):
        service.consume(
            client_request_id="9" * 32,
            expected_package_fingerprint="0" * 64,
        )


def test_source_change_after_approval_invalidates_one_shot_receipt() -> None:
    original = _snapshot("todo:1", ContextDataClass.PERSONAL)
    resolver = MutableResolver(original)
    service = ContextExchangeService(resolver)
    proposal = _stage(service, "a" * 32)
    package_fingerprint = _field(proposal, "Fingerprint package")
    service.approve(
        session_id=proposal.session_id,
        action_id=proposal.pending_approval["id"],
        always_allow=False,
    )
    resolver.values["todo:1"] = replace(
        original,
        fingerprint="d" * 64,
        revision="revision-2",
    )

    with pytest.raises(ContextExchangeError, match="^context_source_stale$"):
        service.consume(
            client_request_id="a" * 32,
            expected_package_fingerprint=package_fingerprint,
        )
    with pytest.raises(ContextExchangeError, match="^context_receipt_not_approved$"):
        service.consume(
            client_request_id="a" * 32,
            expected_package_fingerprint=package_fingerprint,
        )
