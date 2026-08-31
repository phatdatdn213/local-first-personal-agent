"""HTTP projection for the local Orchestrator cloud-handoff workflow."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from enum import Enum
from typing import Any, Literal, Self, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.integrations.orchestrator_cloud import (
    OrchestratorCloudBridge,
    OrchestratorCloudBridgeError,
)

_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")

_RESULT_JSON_ERRORS = frozenset(
    {
        "cloud_result_invalid",
        "cloud_result_payload_invalid",
        "language_coach_result_invalid",
        "language_coach_result_json_invalid",
        "learning_plan_result_invalid",
        "learning_plan_result_json_invalid",
        "research_result_invalid",
        "research_result_json_invalid",
    }
)
_RESULT_SIZE_ERRORS = frozenset(
    {
        "language_coach_result_size_invalid",
        "learning_plan_result_size_invalid",
        "research_result_size_invalid",
    }
)
_RESEARCH_SOURCE_ERRORS = frozenset(
    {
        "research_citation_id_invalid",
        "research_citation_invalid",
        "research_citation_reference_unknown",
        "research_citation_schema_invalid",
        "research_citation_unused",
        "research_citation_url_invalid",
        "research_citation_url_not_public",
        "research_citations_invalid",
        "research_claim_citations_invalid",
        "research_claim_citations_missing",
        "research_no_results_evidence_invalid",
    }
)
_RESEARCH_SCHEMA_ERRORS = frozenset(
    {
        "research_claim_id_invalid",
        "research_claim_invalid",
        "research_claim_schema_invalid",
        "research_claim_text_invalid",
        "research_claims_invalid",
        "research_claims_missing",
        "research_no_results_invalid",
        "research_result_schema_invalid",
        "research_result_version_invalid",
        "research_summary_invalid",
    }
)
_EMAIL_SCHEMA_ERRORS = frozenset(
    {
        "email_draft_assumptions_invalid",
        "email_draft_body_invalid",
        "email_draft_invalid",
        "email_draft_schema_invalid",
        "email_draft_subject_invalid",
        "email_draft_version_invalid",
    }
)


class CloudWorkflow(str, Enum):
    PUBLIC_RESEARCH = "public_research"
    EMAIL_DRAFT = "email_draft"
    LEARNING_PLAN = "learning_plan"
    LANGUAGE_PRACTICE = "language_practice"
    KNOWLEDGE_ANSWER = "knowledge_answer"


class CloudExecutionMode(str, Enum):
    MANUAL = "manual"
    API = "api"


class CloudExecutionChannel(str, Enum):
    MANUAL = "manual"
    LOCAL = "local"
    CLOUD = "cloud"


class CloudHandoffState(str, Enum):
    PREPARED = "prepared"
    SUBMITTING = "submitting"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"
    CANCELLED = "cancelled"


class CloudFailureReason(str, Enum):
    WEB_RESEARCH_UNAVAILABLE = "web_research_unavailable"
    CLOUD_ADVISORY_FAILED = "cloud_advisory_failed"


class SpecialistLifecycleState(str, Enum):
    STAGED = "staged"
    CLAIMED = "claimed"
    WAITING_FOR_USER = "waiting_for_user"
    API_READY = "api_ready"
    SUBMITTING = "submitting"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


class CloudHandoffPrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_request_id: str = Field(min_length=32, max_length=32)
    workflow: CloudWorkflow
    objective: str = Field(min_length=1, max_length=1_200)
    constraints: list[str] = Field(default_factory=list, max_length=8)
    recipient: str | None = Field(default=None, max_length=300)
    public_data_confirmed: bool = False
    execution_channel: CloudExecutionChannel = CloudExecutionChannel.MANUAL

    @field_validator("client_request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        if not _ID_PATTERN.fullmatch(value):
            raise ValueError("Mã yêu cầu không hợp lệ.")
        return value

    @field_validator("objective")
    @classmethod
    def validate_objective(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Mục tiêu không được để trống.")
        return normalized

    @field_validator("constraints")
    @classmethod
    def validate_constraints(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip() or len(item) > 500:
                raise ValueError("Mỗi yêu cầu bổ sung phải dài 1–500 ký tự.")
            normalized.append(item.strip())
        return normalized

    @field_validator("recipient")
    @classmethod
    def validate_recipient(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @model_validator(mode="after")
    def validate_workflow_recipient(self) -> Self:
        if self.execution_channel is CloudExecutionChannel.LOCAL and self.workflow not in {
            CloudWorkflow.EMAIL_DRAFT,
            CloudWorkflow.LEARNING_PLAN,
            CloudWorkflow.LANGUAGE_PRACTICE,
            CloudWorkflow.KNOWLEDGE_ANSWER,
        }:
            raise ValueError("Workflow này chưa hỗ trợ chạy local.")
        if self.workflow is CloudWorkflow.KNOWLEDGE_ANSWER:
            raise ValueError("Ask My Knowledge chỉ dùng API context pack chuyên biệt.")
        if self.workflow is CloudWorkflow.EMAIL_DRAFT:
            if self.recipient is None:
                raise ValueError("Hãy nhập người nhận cho bản nháp email.")
            return self
        if self.recipient is not None:
            raise ValueError("Chỉ công việc soạn email mới nhận thông tin người nhận.")
        return self


class CloudHandoffResultRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_result: str = Field(min_length=1, max_length=131_072)


class CloudStatusResponse(BaseModel):
    available: bool
    manual_available: bool
    local_available: bool
    local_workflows: list[CloudWorkflow]
    api_available: bool
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_local_workflows(self) -> Self:
        if (
            len(self.local_workflows) != len(set(self.local_workflows))
            or any(
                workflow
                not in {
                    CloudWorkflow.EMAIL_DRAFT,
                    CloudWorkflow.LEARNING_PLAN,
                    CloudWorkflow.LANGUAGE_PRACTICE,
                    CloudWorkflow.KNOWLEDGE_ANSWER,
                }
                for workflow in self.local_workflows
            )
            or self.local_available != bool(self.local_workflows)
            or self.available
            != (self.manual_available or self.local_available or self.api_available)
        ):
            raise ValueError("Trạng thái kênh local không hợp lệ.")
        return self


class CloudHandoffResponse(BaseModel):
    execution_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    execution_mode: CloudExecutionMode
    execution_channel: CloudExecutionChannel
    provider_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    model_id: str = Field(
        min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$"
    )
    state: CloudHandoffState
    workflow: CloudWorkflow
    requested_action: str
    step_id: Literal["s1"]
    completed_steps: int = Field(ge=0, le=1)
    total_steps: Literal[1]
    prompt: str | None = None
    result: dict[str, Any] | None = None
    failure_reason: CloudFailureReason | None = None

    @model_validator(mode="after")
    def validate_execution_provenance(self) -> Self:
        if (self.execution_mode, self.execution_channel) not in {
            (CloudExecutionMode.MANUAL, CloudExecutionChannel.MANUAL),
            (CloudExecutionMode.API, CloudExecutionChannel.LOCAL),
            (CloudExecutionMode.API, CloudExecutionChannel.CLOUD),
        } or (
            self.execution_channel is CloudExecutionChannel.LOCAL
            and self.workflow
            not in {
                CloudWorkflow.EMAIL_DRAFT,
                CloudWorkflow.LEARNING_PLAN,
                CloudWorkflow.LANGUAGE_PRACTICE,
                CloudWorkflow.KNOWLEDGE_ANSWER,
            }
        ):
            raise ValueError("Nguồn thực thi không hợp lệ.")
        return self


class SpecialistReviewItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    state: SpecialistLifecycleState
    workflow: CloudWorkflow
    execution_mode: CloudExecutionMode
    execution_channel: CloudExecutionChannel
    provider_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    model_id: str = Field(
        min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$"
    )
    created_at: str = Field(min_length=1, max_length=64)
    updated_at: str = Field(min_length=1, max_length=64)
    failure_code: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[a-z][a-z0-9_]{0,99}$",
    )

    @field_validator("created_at", "updated_at")
    @classmethod
    def validate_timestamp(cls, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError("Thời gian lifecycle không hợp lệ.") from error
        if parsed.tzinfo is None:
            raise ValueError("Thời gian lifecycle phải có timezone.")
        return value

    @model_validator(mode="after")
    def validate_failure_code(self) -> Self:
        failed = self.state in {
            SpecialistLifecycleState.FAILED,
            SpecialistLifecycleState.NEEDS_REVIEW,
        }
        if failed != (self.failure_code is not None):
            raise ValueError("Safe failure code không khớp lifecycle state.")
        if (self.execution_mode, self.execution_channel) not in {
            (CloudExecutionMode.MANUAL, CloudExecutionChannel.MANUAL),
            (CloudExecutionMode.API, CloudExecutionChannel.LOCAL),
            (CloudExecutionMode.API, CloudExecutionChannel.CLOUD),
        }:
            raise ValueError("Nguồn thực thi không hợp lệ.")
        return self


class SpecialistReviewDetail(SpecialistReviewItem):
    schema_version: Literal["specialist_lifecycle_detail.v1"]
    requested_action: str = Field(min_length=1, max_length=64)
    step_id: Literal["s1"]
    attempt_count: int = Field(ge=0, le=1)
    completed_steps: int = Field(ge=0, le=1)
    total_steps: Literal[1]
    is_terminal: bool

    @model_validator(mode="after")
    def validate_detail_state(self) -> Self:
        terminal = self.state in {
            SpecialistLifecycleState.COMPLETED,
            SpecialistLifecycleState.FAILED,
            SpecialistLifecycleState.NEEDS_REVIEW,
        }
        if self.is_terminal != terminal or self.completed_steps != (
            1 if self.state is SpecialistLifecycleState.COMPLETED else 0
        ):
            raise ValueError("Lifecycle detail không nhất quán.")
        return self


class SpecialistReviewPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["specialist_lifecycle_page.v1"]
    items: list[SpecialistReviewItem] = Field(max_length=50)
    state_filter: SpecialistLifecycleState | None = None
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0, le=10_000)
    next_offset: int | None = Field(default=None, ge=0, le=10_000)

    @model_validator(mode="after")
    def validate_page(self) -> Self:
        if len(self.items) > self.limit or (
            self.state_filter is not None
            and any(item.state is not self.state_filter for item in self.items)
        ):
            raise ValueError("Lifecycle page không nhất quán.")
        if self.next_offset is not None and (
            self.next_offset != self.offset + self.limit or len(self.items) != self.limit
        ):
            raise ValueError("Lifecycle pagination không hợp lệ.")
        return self


def _bridge(request: Request) -> OrchestratorCloudBridge:
    bridge = cast(
        OrchestratorCloudBridge | None,
        getattr(request.app.state, "orchestrator_cloud_bridge", None),
    )
    if bridge is None:
        raise HTTPException(
            status_code=503,
            detail="Orchestrator local chưa sẵn sàng.",
        )
    return bridge


def _natural_bridge_error(error: OrchestratorCloudBridgeError) -> HTTPException:
    code = error.code
    if code in {
        "orchestrator_bridge_unavailable",
        "orchestrator_bridge_closed",
        "cloud_bridge_runtime_unavailable",
        "cloud_store_open_failed",
        "cloud_store_parent_missing",
        "cloud_store_parent_invalid",
        "cloud_store_file_invalid",
        "specialist_dispatch_lifecycle_closed",
        "specialist_dispatch_store_open_failed",
        "specialist_dispatch_parent_invalid",
        "specialist_dispatch_path_invalid",
        "specialist_dispatch_lease_unavailable",
        "cloud_provider_not_configured",
        "cloud_provider_activation_required",
        "local_provider_activation_failed",
        "local_provider_activation_required",
        "local_provider_model_mismatch",
        "local_mentor_provider_activation_failed",
        "local_mentor_provider_activation_required",
        "local_mentor_provider_model_mismatch",
        "local_knowledge_provider_activation_failed",
        "local_knowledge_provider_activation_required",
        "local_knowledge_provider_model_mismatch",
        "local_knowledge_answer_not_qualified",
        "ollama_unavailable",
        "ollama_http_error",
        "ollama_model_not_found",
        "ollama_model_ambiguous",
        "ollama_version_invalid",
        "ollama_tags_invalid",
    }:
        return HTTPException(
            status_code=503,
            detail=(
                "Orchestrator hoặc mô hình AI local chưa sẵn sàng. "
                "Hãy kiểm tra Ollama và thư mục orchestrator-agent."
            ),
        )
    if code in {"cloud_handoff_not_found", "specialist_dispatch_not_found"}:
        return HTTPException(status_code=404, detail="Không tìm thấy yêu cầu AI này.")
    if "idempotency_conflict" in code or "result_conflict" in code:
        return HTTPException(
            status_code=409,
            detail="Yêu cầu đã tồn tại nhưng nội dung không còn khớp.",
        )
    if code in {
        "cloud_manual_handoff_not_pending",
        "cloud_result_state_invalid",
        "cloud_handoff_mode_mismatch",
        "specialist_dispatch_manual_not_waiting",
        "specialist_dispatch_manual_state_invalid",
        "specialist_dag_execution_mode_conflict",
        "specialist_dag_manual_step_mismatch",
        "specialist_execution_state_mismatch",
    }:
        return HTTPException(
            status_code=409,
            detail="Yêu cầu này không còn ở trạng thái chờ kết quả.",
        )
    if code in {
        "cloud_result_binding_mismatch",
        "specialist_handoff_binding_mismatch",
        "specialist_dispatch_handoff_binding_mismatch",
        "specialist_dispatch_invocation_drift",
        "specialist_invocation_drift",
    }:
        return HTTPException(
            status_code=422,
            detail=(
                "Kết quả này thuộc một yêu cầu khác. Hãy sao chép lại toàn bộ "
                "prompt của yêu cầu đang hiển thị rồi thử lại."
            ),
        )
    if code in _RESULT_JSON_ERRORS:
        return HTTPException(
            status_code=422,
            detail=(
                "AI chưa trả về một JSON object hợp lệ. Hãy gửi lại toàn bộ "
                "prompt, rồi dán kết quả từ dấu { đầu tiên đến dấu } cuối cùng; "
                "không kèm khung ```json hoặc lời giải thích."
            ),
        )
    if code in _RESULT_SIZE_ERRORS:
        return HTTPException(
            status_code=422,
            detail=(
                "Kết quả quá dài để kiểm tra an toàn. Hãy gửi lại toàn bộ prompt "
                "và yêu cầu AI rút gọn trước khi dán lại."
            ),
        )
    if code in _RESEARCH_SOURCE_ERRORS:
        return HTTPException(
            status_code=422,
            detail=(
                "Kết quả nghiên cứu chưa có nguồn PUBLIC hợp lệ cho mọi kết luận. "
                "Hãy gửi lại toàn bộ prompt và yêu cầu AI tra cứu web, kèm "
                "URL https công khai cho từng kết luận."
            ),
        )
    if code in _RESEARCH_SCHEMA_ERRORS:
        return HTTPException(
            status_code=422,
            detail=(
                "JSON nghiên cứu còn thiếu hoặc sai trường bắt buộc. Đừng tự sửa "
                "JSON; hãy gửi lại toàn bộ prompt để AI tạo lại đúng định dạng."
            ),
        )
    if code in _EMAIL_SCHEMA_ERRORS:
        return HTTPException(
            status_code=422,
            detail=(
                "JSON bản nháp email còn thiếu hoặc sai trường bắt buộc. Đừng tự "
                "sửa JSON; hãy gửi lại toàn bộ prompt để AI tạo lại."
            ),
        )
    if code.startswith("learning_plan_"):
        return HTTPException(
            status_code=422,
            detail=(
                "JSON lộ trình học/nghiên cứu còn thiếu hoặc sai trường bắt buộc. Đừng tự "
                "sửa JSON; hãy gửi lại toàn bộ prompt để AI tạo lại đúng định dạng."
            ),
        )
    if code.startswith("language_coach_"):
        return HTTPException(
            status_code=422,
            detail=(
                "Phản hồi luyện ngoại ngữ còn thiếu hoặc sai trường bắt buộc. "
                "Đừng tự sửa JSON; hãy gửi lại toàn bộ prompt để AI tạo lại đúng "
                "định dạng."
            ),
        )
    if code.startswith("knowledge_"):
        return HTTPException(
            status_code=422,
            detail="Câu trả lời local hoặc dẫn nguồn chưa đúng contract bắt buộc.",
        )
    if code.startswith("cloud_result_") or code.startswith("email_draft_"):
        return HTTPException(
            status_code=422,
            detail=(
                "Kết quả chưa đúng định dạng. Hãy dán toàn bộ JSON AI trả về, "
                "không kèm khung Markdown."
            ),
        )
    if code in {
        "cloud_restricted_input",
        "cloud_egress_denied",
        "cloud_source_reference_denied",
        "cloud_classification_confirmation_required",
    }:
        return HTTPException(
            status_code=422,
            detail=(
                "Nội dung có dấu hiệu không phù hợp để gửi ra ngoài. "
                "Không dùng file công ty, dữ liệu khách hàng hoặc thông tin bí mật."
            ),
        )
    if code in {
        "cloud_capability_unsupported",
        "cloud_result_contract_unsupported",
        "cloud_action_denied",
        "cloud_action_binding_required",
        "cloud_local_workflow_unsupported",
        "cloud_provider_scope_denied",
        "specialist_dependency_prompt_not_supported",
    }:
        return HTTPException(
            status_code=422,
            detail="Loại công việc này chưa được hỗ trợ qua kênh AI đã chọn.",
        )
    if code in {
        "cloud_bridge_request_invalid",
        "cloud_bridge_request_too_large",
    }:
        return HTTPException(status_code=400, detail="Yêu cầu gửi tới Orchestrator không hợp lệ.")
    if code == "orchestrator_bridge_timeout":
        return HTTPException(
            status_code=504,
            detail="Orchestrator local phản hồi quá chậm. Chưa có dữ liệu nào được gửi ra ngoài.",
        )
    return HTTPException(
        status_code=502,
        detail="Orchestrator local trả về phản hồi không hợp lệ.",
    )


def _public_handoff(value: dict[str, Any]) -> CloudHandoffResponse:
    provider_id, model_id = _execution_identity(
        CloudWorkflow(value["workflow"]),
        CloudExecutionChannel(value["execution_channel"]),
    )
    return CloudHandoffResponse(
        execution_id=value["execution_id"],
        execution_mode=CloudExecutionMode(value["execution_mode"]),
        execution_channel=CloudExecutionChannel(value["execution_channel"]),
        provider_id=provider_id,
        model_id=model_id,
        state=CloudHandoffState(value["state"]),
        workflow=CloudWorkflow(value["workflow"]),
        requested_action=value["requested_action"],
        step_id=value["step_id"],
        completed_steps=value["completed_steps"],
        total_steps=value["total_steps"],
        prompt=value["prompt"],
        result=(dict(value["result"]) if value["result"] is not None else None),
        failure_reason=(
            CloudFailureReason(value["failure_reason"])
            if value.get("failure_reason") is not None
            else None
        ),
    )


def _execution_identity(
    workflow: CloudWorkflow,
    channel: CloudExecutionChannel,
) -> tuple[str, str]:
    if channel is CloudExecutionChannel.MANUAL:
        return ("chatgpt_manual", "user_selected_unverified")
    if channel is CloudExecutionChannel.CLOUD:
        return ("openai_responses_api", "gpt-5-mini-2025-08-07")
    providers = {
        CloudWorkflow.EMAIL_DRAFT: "ollama_local_email_draft",
        CloudWorkflow.LEARNING_PLAN: "ollama_local_mentor",
        CloudWorkflow.LANGUAGE_PRACTICE: "ollama_local_language_coach",
        CloudWorkflow.KNOWLEDGE_ANSWER: "ollama_local_knowledge_answer",
    }
    try:
        return (providers[workflow], "qwen2.5:3b-instruct")
    except KeyError as error:
        raise ValueError("Local workflow identity không hợp lệ.") from error


def _review_identity(value: dict[str, Any]) -> dict[str, Any]:
    workflow = CloudWorkflow(value["workflow"])
    channel = CloudExecutionChannel(value["execution_channel"])
    provider_id, model_id = _execution_identity(workflow, channel)
    return {**value, "provider_id": provider_id, "model_id": model_id}


def create_cloud_handoff_router(
    *,
    verify_cloud_access: Callable[..., None],
) -> APIRouter:
    router = APIRouter(
        prefix="/orchestrator/cloud",
        tags=["orchestrator-cloud"],
        dependencies=[Depends(verify_cloud_access)],
    )

    @router.get("/status", response_model=CloudStatusResponse)
    async def cloud_status(request: Request) -> CloudStatusResponse:
        try:
            return CloudStatusResponse(**(await _bridge(request).status()))
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    @router.post("/handoffs", response_model=CloudHandoffResponse)
    async def start_handoff(
        body: CloudHandoffPrepareRequest,
        request: Request,
    ) -> CloudHandoffResponse:
        if (
            body.execution_channel in {CloudExecutionChannel.MANUAL, CloudExecutionChannel.CLOUD}
            and body.public_data_confirmed is not True
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Bạn cần xác nhận nội dung là dữ liệu công khai và không chứa "
                    "file công ty hoặc dữ liệu khách hàng."
                ),
            )
        bridge = _bridge(request)
        try:
            if body.execution_channel is CloudExecutionChannel.MANUAL:
                value = await bridge.start(
                    client_request_id=body.client_request_id,
                    objective=body.objective,
                    constraints=body.constraints,
                    workflow=body.workflow.value,
                    recipient=body.recipient,
                )
            elif body.execution_channel is CloudExecutionChannel.LOCAL:
                value = await bridge.execute_local(
                    client_request_id=body.client_request_id,
                    objective=body.objective,
                    constraints=body.constraints,
                    workflow=body.workflow.value,
                    recipient=body.recipient,
                )
            else:
                status = await bridge.status()
                if status.get("api_available") is not True:
                    raise HTTPException(
                        status_code=503,
                        detail="Cloud API chưa được cấu hình cho Orchestrator.",
                    )
                raise HTTPException(
                    status_code=503,
                    detail="Kênh Cloud API chưa được kích hoạt an toàn.",
                )
            return _public_handoff(value)
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    @router.get("/handoffs/{execution_id}", response_model=CloudHandoffResponse)
    async def get_handoff(execution_id: str, request: Request) -> CloudHandoffResponse:
        if not _ID_PATTERN.fullmatch(execution_id):
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu AI này.")
        try:
            return _public_handoff(await _bridge(request).get_execution(execution_id))
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    @router.get("/executions", response_model=SpecialistReviewPage)
    async def list_specialist_executions(
        request: Request,
        state: SpecialistLifecycleState | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=50),
        offset: int = Query(default=0, ge=0, le=10_000),
    ) -> SpecialistReviewPage:
        try:
            value = await _bridge(request).list_executions(
                state=state.value if state is not None else None,
                limit=limit,
                offset=offset,
            )
            return SpecialistReviewPage.model_validate(
                {**value, "items": [_review_identity(item) for item in value["items"]]}
            )
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    @router.get(
        "/executions/{execution_id}",
        response_model=SpecialistReviewDetail,
    )
    async def get_specialist_execution_review(
        execution_id: str,
        request: Request,
    ) -> SpecialistReviewDetail:
        if not _ID_PATTERN.fullmatch(execution_id):
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu AI này.")
        try:
            value = await _bridge(request).get_execution_review(execution_id)
            return SpecialistReviewDetail.model_validate(_review_identity(value))
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    @router.post(
        "/handoffs/{execution_id}/result",
        response_model=CloudHandoffResponse,
    )
    async def import_manual_result(
        execution_id: str,
        body: CloudHandoffResultRequest,
        request: Request,
    ) -> CloudHandoffResponse:
        if not _ID_PATTERN.fullmatch(execution_id):
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu AI này.")
        try:
            value = await _bridge(request).import_manual_result(
                execution_id,
                body.raw_result,
            )
            return _public_handoff(value)
        except OrchestratorCloudBridgeError as error:
            raise _natural_bridge_error(error) from None

    return router


__all__ = [
    "CloudHandoffPrepareRequest",
    "CloudHandoffResponse",
    "CloudHandoffResultRequest",
    "CloudStatusResponse",
    "CloudExecutionChannel",
    "CloudExecutionMode",
    "CloudFailureReason",
    "CloudHandoffState",
    "CloudWorkflow",
    "SpecialistLifecycleState",
    "SpecialistReviewDetail",
    "SpecialistReviewItem",
    "SpecialistReviewPage",
    "create_cloud_handoff_router",
]
