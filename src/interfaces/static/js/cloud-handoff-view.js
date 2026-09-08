import { parseCloudPromptPreview } from "./cloud-prompt-preview.js";
import { renderEmailDraftResult } from "./email-draft-view.js";
import { renderLanguageCoachResult } from "./language-coach-view.js";
import { renderMentorPlanResult } from "./mentor-plan-view.js";
import { renderPublicResearchResult } from "./public-research-view.js";
import { element } from "./ui.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260902-hybrid-storage-1";
export {
  applySpecialistWorkspaceAvailability as applyCloudAvailability,
} from "./specialist-workspace-view.js?v=20260901-ux-refresh-1";

function documentRef() {
  return element("cloudResultContent").ownerDocument || document;
}

function textNode(tagName, text, className = "") {
  const node = documentRef().createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

export function setCloudWorkflowStatus(message, kind = "info") {
  const status = element("cloudWorkflowStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function resetCloudHandoffView() {
  element("cloudPromptOutput").value = "";
  element("cloudResultInput").value = "";
  element("cloudPromptPreview").replaceChildren();
  element("copyCloudPromptButton").disabled = true;
  element("cloudTechnicalContract").open = false;
  element("cloudPromptCard").hidden = true;
  element("cloudResultInputCard").hidden = true;
  element("cloudResultCard").hidden = true;
  element("cloudResultContent").replaceChildren();
  element("saveSpecialistKnowledgeStatus").textContent = "";
  element("cloudPromptStepLabel").textContent = "Bước 1";
  element("cloudResultStepLabel").textContent = "Bước 2";
  element("cloudExecutionProgress").textContent = "";
  setCloudWorkflowStatus("Sẵn sàng tạo yêu cầu mới.");
}

function applyExecutionProgress(value) {
  const completed = Number.isInteger(value?.completed_steps)
    ? value.completed_steps
    : 0;
  const total = Number.isInteger(value?.total_steps) ? value.total_steps : 1;
  const current = Math.min(completed + 1, total);
  element("cloudPromptStepLabel").textContent = `Prompt ${current}/${total}`;
  element("cloudResultStepLabel").textContent = `Kết quả ${current}/${total}`;
  element("cloudExecutionProgress").textContent =
    total > 1
      ? `Workflow có ${total} bước; Orchestrator đã hoàn thành ${completed}/${total}.`
      : "Workflow có một bước.";
  return { completed, current, total };
}

function renderCloudPromptPreview(rawPrompt) {
  const container = element("cloudPromptPreview");
  const copyButton = element("copyCloudPromptButton");
  container.replaceChildren();
  const preview = parseCloudPromptPreview(rawPrompt);
  if (!preview) {
    container.appendChild(
      textNode(
        "p",
        "Không thể tạo bản xem trước — hãy mở nội dung đầy đủ trước khi sao chép.",
        "cloud-preview-error",
      ),
    );
    copyButton.disabled = true;
    return false;
  }

  container.appendChild(textNode("span", preview.capabilityLabel, "card-kicker"));
  container.appendChild(textNode("h4", "Mục tiêu"));
  container.appendChild(textNode("p", preview.objective));
  if (preview.referenceDate) {
    container.appendChild(
      textNode(
        "p",
        `Mốc thông tin: ${preview.referenceDate}`,
        "cloud-preview-reference-date",
      ),
    );
  }
  if (preview.dependencyCount > 0) {
    container.appendChild(
      textNode(
        "p",
        `Ngữ cảnh PUBLIC từ bước trước: ${preview.dependencyCount} kết quả đã kiểm tra.`,
        "cloud-preview-dependency-count",
      ),
    );
  }
  if (preview.constraints.length) {
    container.appendChild(textNode("h4", "Yêu cầu kèm theo"));
    const list = documentRef().createElement("ul");
    for (const constraint of preview.constraints) {
      list.appendChild(textNode("li", constraint));
    }
    container.appendChild(list);
  }
  copyButton.disabled = false;
  return true;
}

export function showPreparedCloudHandoff(value) {
  const prompt = String(value?.prompt || "");
  const progress = applyExecutionProgress(value);
  element("cloudPromptOutput").value = prompt;
  element("cloudTechnicalContract").open = false;
  element("cloudPromptCard").hidden = false;
  element("cloudResultInputCard").hidden = false;
  element("cloudResultCard").hidden = true;
  element("cloudResultContent").replaceChildren();
  if (renderCloudPromptPreview(prompt)) {
    setCloudWorkflowStatus(
      progress.completed > 0
        ? `Đã hoàn thành bước ${progress.completed}/${progress.total}. Prompt cho bước ${progress.current} đã sẵn sàng; chưa có dữ liệu nào tự động gửi ra ngoài.`
        : "Yêu cầu đã sẵn sàng. Hãy đọc bản xem trước trước khi quyết định gửi sang AI.",
      "success",
    );
  } else {
    setCloudWorkflowStatus(
      "Không thể xác minh bản xem trước nên chức năng sao chép tự động đã được khóa.",
      "error",
    );
  }
}

export function showCompletedCloudHandoff(value) {
  const container = element("cloudResultContent");
  container.replaceChildren();
  if (value?.execution_channel && value?.provider_id && value?.model_id) {
    const technical = document.createElement("details");
    technical.className = "technical-details";
    technical.appendChild(textNode("summary", "Chi tiết kỹ thuật"));
    technical.appendChild(textNode(
      "p",
      `Kênh: ${value.execution_channel} · Nhà cung cấp: ${value.provider_id} · Mô hình: ${value.model_id}`,
      "specialist-binding",
    ));
    container.appendChild(technical);
  }
  let rendered = false;
  if (value?.workflow === "public_research") {
    rendered = renderPublicResearchResult(container, value.result || {});
  } else if (value?.workflow === "email_draft") {
    rendered = renderEmailDraftResult(container, value.result || {});
  } else if (value?.workflow === "learning_plan") {
    rendered = renderMentorPlanResult(container, value);
  } else if (value?.workflow === "language_practice") {
    rendered = renderLanguageCoachResult(container, value);
  }
  if (!rendered) {
    container.appendChild(textNode("p", "Kết quả có loại không được hỗ trợ."));
  }
  element("cloudPromptCard").hidden = true;
  element("cloudResultInputCard").hidden = true;
  element("cloudResultCard").hidden = false;
  element("saveSpecialistKnowledgeButton").hidden = !dashboardRequestAllowed(
    `/orchestrator/cloud/handoffs/${value.execution_id}/knowledge-proposal`,
    { method: "POST" },
  );
  setCloudWorkflowStatus(
    Number.isInteger(value?.total_steps) && value.total_steps > 1
      ? `Đã hoàn thành ${value.completed_steps}/${value.total_steps} bước. Kết quả được lưu dưới dạng tư vấn.`
      : "Kết quả đã được Orchestrator kiểm tra và lưu dưới dạng tư vấn.",
    "success",
  );
  element("cloudResultHeading").focus();
}

export function applyCloudHandoffSnapshot(value) {
  if (
    value?.execution_mode === "manual" &&
    value?.state === "prepared" &&
    typeof value?.prompt === "string"
  ) {
    showPreparedCloudHandoff(value);
    return "prepared";
  }
  if (value?.state === "completed" && value?.result) {
    showCompletedCloudHandoff(value);
    return "completed";
  }
  element("cloudPromptCard").hidden = true;
  element("cloudResultInputCard").hidden = true;
  element("cloudResultCard").hidden = true;
  if (value?.state === "failed") {
    setCloudWorkflowStatus(
      value?.failure_reason === "web_research_unavailable"
        ? "AI không thể truy cập web nên không có kết quả nghiên cứu nào được chấp nhận. Hãy tạo yêu cầu mới và thử lại với một AI có thể tra cứu web."
        : "AI không hoàn thành yêu cầu nên không có kết quả nào được chấp nhận. Hãy tạo yêu cầu mới và thử lại.",
      "error",
    );
    return "failed";
  }
  setCloudWorkflowStatus(
    value?.state === "submitting"
      ? value?.execution_channel === "local"
        ? "Local LLM đang xử lý yêu cầu trên máy."
        : "Cloud AI API đang xử lý yêu cầu."
      : value?.state === "needs_review"
        ? value?.execution_channel === "local"
          ? "Chưa xác định Local LLM đã hoàn tất hay chưa. Hệ thống sẽ không tự chạy lại."
          : "Chưa xác định dịch vụ cloud đã nhận yêu cầu hay chưa. Hệ thống sẽ không tự gửi lại."
        : "Yêu cầu chưa thể hoàn tất.",
    "error",
  );
  return String(value?.state || "unknown");
}
