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
        ? "Hỏi đáp trên máy đã sẵn sàng."
        : status?.enabled === true && !answerAllowed
          ? "Hỏi đáp đang ở chế độ chỉ đọc trên iPhone."
        : "Chế độ trả lời đang tắt; Tìm kiếm vẫn dùng được.",
      enabled ? "success" : "warning",
    );
    return status;
  } catch (error) {
    enabled = false;
    setAskKnowledgeEnabled(false);
    setAskKnowledgeStatus(
      "Không đọc được trạng thái Hỏi đáp. Dữ liệu không bị thay đổi; hãy tải lại sau.",
      "error",
    );
    failureHandler(error);
    throw error;
  }
}

export async function runAskMyKnowledge() {
  const question = element("askKnowledgeQuestion").value.trim();
  if (!enabled) {
    setAskKnowledgeStatus("Chế độ trả lời chưa được bật.", "warning");
    return null;
  }
  if (!question) {
    setAskKnowledgeStatus("Hãy nhập câu hỏi cần trả lời từ dữ liệu trên máy.", "error");
    return null;
  }
  setAskKnowledgeBusy(true);
  setAskKnowledgeStatus("Đang tìm nguồn phù hợp trên máy rồi chuẩn bị câu trả lời…");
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
      setAskKnowledgeStatus("Không tìm thấy nguồn phù hợp; mô hình chưa được gọi.", "warning");
    } else {
      setAskKnowledgeStatus(
        `${value?.claims?.length || 0} ý chính có dẫn nguồn trên máy.`,
        "success",
      );
    }
    return value;
  } catch (error) {
    setAskKnowledgeStatus(
      "Hỏi đáp không hoàn tất. Dữ liệu không bị thay đổi; hãy kiểm tra trạng thái rồi thử lại.",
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
