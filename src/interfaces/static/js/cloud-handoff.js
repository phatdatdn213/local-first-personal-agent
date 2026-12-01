import { api } from "./api.js";
import { bindPublicConfirmationGuard } from "./cloud-handoff-confirmation.js";
import { createExclusiveOperationGate } from "./cloud-handoff-operation.js";
import { cloudHandoffPresentation } from "./cloud-handoff-presentation.js?v=20260901-ux-refresh-1";
import { createEmailDraftController } from "./email-draft-controller.js";
import {
  SpecialistExecutionChannel,
  emptySpecialistAvailability,
  executionChannelForWorkflow,
  executionChannelRequiresPublicConfirmation,
  isExecutionChannelAvailable,
  specialistWorkflowCapability,
  validateSpecialistExecutionChannel,
} from "./specialist-execution-channel.js";
import {
  activeSpecialistExecution,
  clearCloudExecutionId,
  createCloudClientRequestId,
  rememberSpecialistExecution,
} from "./cloud-handoff-state.js";
import {
  applyCloudHandoffSnapshot,
  resetCloudHandoffView,
  setCloudWorkflowStatus,
} from "./cloud-handoff-view.js?v=20260916-todo-preview-1";
import {
  createLanguageCoachController,
  populateLanguageCoachLevelOptions,
  populateLanguageCoachTargetOptions,
} from "./language-coach-controller.js";
import { createManualSpecialistController } from "./manual-specialist-controller.js";
import { createMentorPlanController } from "./mentor-plan-controller.js";
import { createMentorTodoController } from "./mentor-todo-controller.js";
import { createMentorProjectExecutionController } from "./mentor-project-execution-controller.js";
import {
  initializeResearchDynamicForm,
  setResearchDynamicFormStatus,
} from "./research-dynamic-form.js";
import { createPublicResearchController } from "./public-research-controller.js";
import { createSpecialistWorkflowRegistry } from "./specialist-workflow-registry.js";
import { createSpecialistWorkspaceCoordinator } from "./specialist-workspace.js?v=20260916-todo-preview-1";
import { element } from "./ui.js";
import { rememberActiveSession } from "./session.js";

export {
  populateLanguageCoachLevelOptions,
  populateLanguageCoachTargetOptions,
};

let failureHandler = () => {};
let approvalPort = null;
let specialistAvailability = emptySpecialistAvailability;
let requestLocked = false;
let invalidatePublicConfirmation = () => false;
let manualSpecialist = null;
let specialistWorkspace = null;
let workflowRegistry = null;
const operationGate = createExclusiveOperationGate();

function selectedWorkflowController() {
  return workflowRegistry.get(element("cloudWorkflow").value);
}

function localCapableWorkflowSelected() {
  return specialistWorkflowCapability(
    element("cloudWorkflow").value,
  ).channels.includes(SpecialistExecutionChannel.LOCAL);
}

function selectedExecutionChannel() {
  return executionChannelForWorkflow(
    element("cloudWorkflow").value,
    element("cloudExecutionChannel").value,
  );
}

function selectedExecutionChannelAvailable() {
  return isExecutionChannelAvailable(
    element("cloudWorkflow").value,
    selectedExecutionChannel(),
    specialistAvailability,
  );
}

function setExecutionChannelOptionAvailability() {
  const workflow = element("cloudWorkflow").value;
  const options = Array.from(element("cloudExecutionChannel").children || []);
  for (const option of options) {
    option.disabled = !isExecutionChannelAvailable(
      workflow,
      option.value,
      specialistAvailability,
    );
  }
}

function applyExecutionChannelPrivacy() {
  const executionChannel = selectedExecutionChannel();
  const localSelected =
    localCapableWorkflowSelected() &&
    executionChannel === SpecialistExecutionChannel.LOCAL;
  element("cloudPublicConfirmationRow").hidden = localSelected;
  const localSubject = selectedWorkflowController().localSubject;
  element("cloudRequestPrivacyNotice").textContent = localSelected
    ? `${localSubject} được xử lý trên máy và không tự động gửi ra ngoài. Lỗi trên máy không tự chuyển sang Cloud.`
    : "Chỉ nhập dữ liệu công khai. Không đưa tệp công ty, dữ liệu khách hàng, mật khẩu, mã kết nối hoặc đường dẫn tệp trên máy vào đây.";
  element("cloudExecutionChannelHelp").textContent = localSelected
    ? selectedWorkflowController().localHelp
    : executionChannel === SpecialistExecutionChannel.MANUAL
      ? "Hệ thống chỉ chuẩn bị nội dung; bạn tự sao chép, gửi và nhập kết quả."
      : "Nội dung công khai sẽ được gửi tới dịch vụ Cloud đã cấu hình. Hãy kiểm tra bản xem trước trước khi xác nhận.";
}

function validatedSnapshotChannel(value, expectedChannel = null) {
  return validateSpecialistExecutionChannel(
    value?.workflow,
    value?.execution_channel,
    expectedChannel,
  );
}

function applyHandoffSnapshot(value, expectedChannel = null) {
  const responseChannel = validatedSnapshotChannel(value, expectedChannel);
  if (
    [
      "email_draft",
      "learning_plan",
      "language_practice",
      "public_research",
    ].includes(value.workflow)
  ) {
    element("cloudWorkflow").value = value.workflow;
  }
  if (
    ["email_draft", "learning_plan", "language_practice"].includes(
      value.workflow,
    )
  ) {
    element("cloudExecutionChannel").value = responseChannel;
  }
  applyWorkflowFields();
  return applyCloudHandoffSnapshot(value);
}

function applyWorkflowFields() {
  const interactionLocked = requestLocked || operationGate.active();
  const workflow = element("cloudWorkflow").value;
  const executionChannel = selectedExecutionChannel();
  const executionAvailable = selectedExecutionChannelAvailable();
  element("prepareCloudPromptButton").textContent =
    cloudHandoffPresentation(workflow, executionChannel)
      .prepareButtonLabel;
  element("prepareCloudPromptButton").disabled =
    interactionLocked || !executionAvailable;
  workflowRegistry.setSelection(workflow, { locked: interactionLocked });
  element("cloudExecutionChannelFields").hidden = !localCapableWorkflowSelected();
  element("cloudExecutionChannel").disabled =
    interactionLocked || !localCapableWorkflowSelected();
  setExecutionChannelOptionAvailability();
  applyExecutionChannelPrivacy();
  element("cloudPublicConfirmation").disabled =
    interactionLocked ||
    !executionAvailable ||
    !executionChannelRequiresPublicConfirmation(executionChannel);
}

function setRequestLocked(value) {
  requestLocked = value === true;
  element("cloudWorkflow").disabled = requestLocked || operationGate.active();
  applyWorkflowFields();
  element("newCloudHandoffButton").disabled = operationGate.active();
  element("cloudResultInput").disabled =
    operationGate.active() || !specialistAvailability.manualAvailable;
  element("submitCloudResultButton").disabled =
    operationGate.active() || !specialistAvailability.manualAvailable;
}

function handleFailure(error, fallbackMessage) {
  setCloudWorkflowStatus(error?.message || fallbackMessage, "error");
  failureHandler(error);
}

async function saveSpecialistResultToKnowledge() {
  const active = activeSpecialistExecution();
  const status = element("saveSpecialistKnowledgeStatus");
  if (!active?.executionId || operationGate.active()) return;
  status.textContent = "Đang tạo bản xem trước…";
  try {
    const data = await api(
      `/orchestrator/cloud/handoffs/${encodeURIComponent(active.executionId)}/knowledge-proposal`,
      { method: "POST" },
    );
    rememberActiveSession(data.session_id, "local_assistant");
    approvalPort.render([data.pending_approval], { focus: true });
    status.textContent = "Preview đang chờ trong mục Hành động; chưa có dữ liệu nào bị thay đổi.";
  } catch (error) {
    status.textContent = `Không thể tạo preview lưu Kiến thức: ${error.message}`;
    failureHandler(error);
  }
}

export async function refreshCloudHandoffStatus() {
  if (!specialistWorkspace) {
    throw new Error("Specialist Workspace chưa được khởi tạo.");
  }
  return specialistWorkspace.refreshStatus();
}

async function restoreCloudHandoff() {
  const activeExecution = activeSpecialistExecution();
  if (!activeExecution) return;
  const { executionId, expectedChannel } = activeExecution;
  if (!operationGate.begin()) return;
  setRequestLocked(requestLocked);
  try {
    const value = await api(`/orchestrator/cloud/handoffs/${executionId}`);
    const responseChannel = validatedSnapshotChannel(value, expectedChannel);
    rememberSpecialistExecution(value.execution_id, responseChannel);
    const state = applyHandoffSnapshot(value, responseChannel);
    setRequestLocked(state !== "unknown");
  } catch (error) {
    if (error?.status === 404) clearCloudExecutionId();
    handleFailure(error, "Không thể khôi phục yêu cầu AI trước đó.");
  } finally {
    operationGate.finish();
    setRequestLocked(requestLocked);
  }
}

async function prepareCloudPrompt(event) {
  event.preventDefault();
  if (
    requestLocked ||
    operationGate.active() ||
    !selectedExecutionChannelAvailable()
  ) {
    return;
  }
  const workflow = element("cloudWorkflow").value;
  const executionChannel = selectedExecutionChannel();
  const presentation = cloudHandoffPresentation(workflow, executionChannel);
  let request;
  try {
    request = selectedWorkflowController().buildRequest();
  } catch (error) {
    if (selectedWorkflowController().handleValidationError(error)) return;
    setCloudWorkflowStatus(
      "Yêu cầu chưa hợp lệ. Hãy kiểm tra lại các trường vừa nhập.",
      "error",
    );
    failureHandler(error);
    return;
  }
  const publicConfirmationRequired =
    executionChannelRequiresPublicConfirmation(executionChannel);
  if (
    publicConfirmationRequired &&
    !element("cloudPublicConfirmation").checked
  ) {
    setCloudWorkflowStatus(
      "Bạn cần xác nhận nội dung là dữ liệu công khai trước khi tiếp tục.",
      "error",
    );
    element("cloudPublicConfirmation").focus();
    return;
  }

  if (!operationGate.begin()) return;
  setRequestLocked(requestLocked);
  setCloudWorkflowStatus(presentation.preparingMessage);
  try {
    const value = await api("/orchestrator/cloud/handoffs", {
      method: "POST",
      body: JSON.stringify({
        client_request_id: createCloudClientRequestId(),
        ...request,
        execution_channel: executionChannel,
        public_data_confirmed:
          publicConfirmationRequired &&
          element("cloudPublicConfirmation").checked,
      }),
    });
    validatedSnapshotChannel(value, executionChannel);
    rememberSpecialistExecution(value.execution_id, executionChannel);
    const state = applyHandoffSnapshot(value, executionChannel);
    if (state === "prepared") element("cloudPromptHeading").focus();
    setRequestLocked(true);
  } catch (error) {
    handleFailure(error, presentation.failureMessage);
  } finally {
    operationGate.finish();
    setRequestLocked(requestLocked);
  }
}

function newCloudHandoff() {
  if (operationGate.active()) return;
  clearCloudExecutionId();
  requestLocked = false;
  element("cloudHandoffForm").reset();
  element("cloudExecutionChannel").value = SpecialistExecutionChannel.LOCAL;
  for (const controller of workflowRegistry.values()) controller.reset();
  applyWorkflowFields();
  resetCloudHandoffView();
  setRequestLocked(false);
  selectedWorkflowController().focus();
}

function normalizedResearchTopic(value) {
  const topic = String(value ?? "")
    .normalize("NFC")
    .replace(/\s+/gu, " ")
    .trim();
  if (
    !topic ||
    topic.length > 400 ||
    /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u.test(topic) ||
    !/[\p{L}\p{N}]/u.test(topic)
  ) {
    return "";
  }
  return topic;
}

function prefillResearchDraft(topicValue) {
  if (
    requestLocked ||
    operationGate.active() ||
    !workflowRegistry
  ) {
    return Object.freeze({ prepared: false, reason: "workflow_locked" });
  }
  const topic = normalizedResearchTopic(topicValue);
  if (!topic) {
    return Object.freeze({ prepared: false, reason: "invalid_topic" });
  }
  const researchController = workflowRegistry.get("public_research");
  const current = researchController.values();
  if (!current || typeof current !== "object" || Array.isArray(current)) {
    return Object.freeze({ prepared: false, reason: "form_unavailable" });
  }

  element("cloudWorkflow").value = "public_research";
  researchController.setValues({
    ...current,
    intentFields: { ...(current.intentFields || {}) },
    topic,
  });
  applyWorkflowFields();
  invalidatePublicConfirmation();
  element("cloudPublicConfirmation").checked = false;
  setCloudWorkflowStatus(
    "Đã điền chủ đề từ lệnh giọng nói. Chưa chuẩn bị hoặc gửi yêu cầu.",
    "success",
  );
  setResearchDynamicFormStatus(
    "Hãy chọn mục đích, trình độ và định dạng kết quả trước khi tiếp tục.",
  );
  researchController.focusField("topic");
  return Object.freeze({ prepared: true });
}

export function initializeSpecialistWorkspace({
  approvalPort: platformApprovalPort,
  onFailure,
} = {}) {
  if (typeof platformApprovalPort?.render !== "function") {
    throw new TypeError("Specialist cần platform approval port.");
  }
  approvalPort = platformApprovalPort;
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  const mentorTodoController = createMentorTodoController({
    approvalPort,
    onFailure: failureHandler,
  });
  mentorTodoController.initialize();
  createMentorProjectExecutionController({
    approvalPort,
    mentorTodoController,
    onFailure: failureHandler,
  }).initialize();
  const researchForm = initializeResearchDynamicForm();
  workflowRegistry = createSpecialistWorkflowRegistry({
    email_draft: createEmailDraftController({
      setWorkflowStatus: setCloudWorkflowStatus,
    }),
    language_practice: createLanguageCoachController({
      onStateChange: applyWorkflowFields,
      setWorkflowStatus: setCloudWorkflowStatus,
    }),
    learning_plan: createMentorPlanController({
      setWorkflowStatus: setCloudWorkflowStatus,
    }),
    public_research: createPublicResearchController({
      researchForm,
      setResearchStatus: setResearchDynamicFormStatus,
      setWorkflowStatus: setCloudWorkflowStatus,
    }),
  });
  manualSpecialist = createManualSpecialistController({
    applySnapshot: applyHandoffSnapshot,
    availability: () => specialistAvailability,
    handleFailure,
    operationGate,
    setLocked: (value = requestLocked) => setRequestLocked(value),
    setStatus: setCloudWorkflowStatus,
    validateSnapshot: validatedSnapshotChannel,
  });
  if (
    ![
      SpecialistExecutionChannel.LOCAL,
      SpecialistExecutionChannel.CLOUD,
    ].includes(element("cloudExecutionChannel").value)
  ) {
    element("cloudExecutionChannel").value = SpecialistExecutionChannel.LOCAL;
  }
  const form = element("cloudHandoffForm");
  const clearValidationStatus = () => {
    if (operationGate.active()) return;
    setCloudWorkflowStatus("");
    selectedWorkflowController().clearValidationStatus();
  };
  form.addEventListener("input", clearValidationStatus);
  form.addEventListener("change", clearValidationStatus);
  invalidatePublicConfirmation = bindPublicConfirmationGuard({
    form,
    confirmation: element("cloudPublicConfirmation"),
    onInvalidated: () => {
      setCloudWorkflowStatus(
        "Nội dung đã thay đổi. Hãy đọc lại và xác nhận đây là dữ liệu công khai lần nữa.",
      );
    },
  });
  element("cloudWorkflow").addEventListener("change", () => {
    applyWorkflowFields();
    selectedWorkflowController().clearValidationStatus();
  });
  element("cloudExecutionChannel").addEventListener("change", () => {
    applyWorkflowFields();
  });
  form.addEventListener("submit", (event) => {
    void prepareCloudPrompt(event);
  });
  element("copyCloudPromptButton").addEventListener("click", () => {
    void manualSpecialist.copyPrompt();
  });
  element("submitCloudResultButton").addEventListener("click", () => {
    void manualSpecialist.submitResult();
  });
  element("newCloudHandoffButton").addEventListener("click", newCloudHandoff);
  element("saveSpecialistKnowledgeButton").addEventListener("click", () => {
    void saveSpecialistResultToKnowledge();
  });
  specialistWorkspace = createSpecialistWorkspaceCoordinator({
    onAvailability(availability) {
      specialistAvailability = availability;
      setRequestLocked(requestLocked);
    },
    onFailure(error) {
      failureHandler(error);
    },
    restoreSession: restoreCloudHandoff,
  });

  setRequestLocked(false);
  specialistWorkspace.initialize();
  return Object.freeze({
    prefillResearchDraft,
    refresh: () => specialistWorkspace.refresh(),
    refreshStatus: refreshCloudHandoffStatus,
    subscribeAvailability: (subscriber) =>
      specialistWorkspace.subscribeAvailability(subscriber),
  });
}

export const initializeCloudHandoff = initializeSpecialistWorkspace;
