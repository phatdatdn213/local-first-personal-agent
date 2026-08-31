import { api } from "./api.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260831-phase26-release-1";
import {
  renderAskKnowledgeResult,
  setAskKnowledgeBusy,
  setAskKnowledgeEnabled,
  setAskKnowledgeStatus,
} from "./ask-my-knowledge-view.js?v=20260829-phase25-local-ai-2";
import { element } from "./ui.js";

let failureHandler = () => {};
let enabled = false;
let initialized = false;

export async function refreshAskKnowledgeStatus() {
  try {
    const status = await api("/ask-my-knowledge/status");
    const answerAllowed = dashboardRequestAllowed("/ask-my-knowledge/answers", {
      method: "post",
    });
    enabled = status?.enabled === true && answerAllowed;
    setAskKnowledgeEnabled(enabled);
    setAskKnowledgeStatus(
      enabled
        ? `Kênh: local · Provider: ${status.provider} · Model: ${status.model} · đã sẵn sàng.`
        : status?.enabled === true && !answerAllowed
          ? `Kênh: local · Provider: ${status.provider} · Model: ${status.model} · iPhone chỉ đọc.`
        : "Answer mode đang tắt cho tới khi live qualification thành công; Search vẫn dùng được.",
      enabled ? "success" : "warning",
    );
    return status;
  } catch (error) {
    enabled = false;
    setAskKnowledgeEnabled(false);
    setAskKnowledgeStatus(
      error?.message || "Không đọc được trạng thái Ask My Knowledge.",
      "error",
    );
    failureHandler(error);
    throw error;
  }
}

export async function runAskMyKnowledge() {
  const question = element("askKnowledgeQuestion").value.trim();
  if (!enabled) {
    setAskKnowledgeStatus("Answer mode chưa được bật sau qualification.", "warning");
    return null;
  }
  if (!question) {
    setAskKnowledgeStatus("Hãy nhập câu hỏi cần trả lời từ dữ liệu local.", "error");
    return null;
  }
  setAskKnowledgeBusy(true);
  setAskKnowledgeStatus("Đang tìm context local rồi gọi đúng một specialist local…");
  try {
    const value = await api("/ask-my-knowledge/answers", {
      method: "POST",
      body: JSON.stringify({
        question,
        mode: element("askKnowledgeMode").value,
      }),
    });
    renderAskKnowledgeResult(value);
    if (value?.status === "no_context") {
      setAskKnowledgeStatus("Không có context phù hợp; model không được gọi.", "warning");
    } else {
      setAskKnowledgeStatus(
        `${value?.claims?.length || 0} claim có dẫn nguồn local.`,
        "success",
      );
    }
    return value;
  } catch (error) {
    setAskKnowledgeStatus(
      error?.message || "Ask My Knowledge không hoàn tất.",
      "error",
    );
    failureHandler(error);
    throw error;
  } finally {
    setAskKnowledgeBusy(false);
    setAskKnowledgeEnabled(enabled);
  }
}

export function initializeAskMyKnowledge({ onFailure } = {}) {
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  if (!initialized) {
    initialized = true;
    element("askKnowledgeForm").addEventListener("submit", (event) => {
      event.preventDefault();
      void runAskMyKnowledge().catch(() => {});
    });
  }
  setAskKnowledgeEnabled(false);
  void refreshAskKnowledgeStatus().catch(() => {});
  return { refreshStatus: refreshAskKnowledgeStatus };
}
