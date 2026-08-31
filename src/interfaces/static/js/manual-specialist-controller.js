import { api } from "./api.js";
import { copyCompleteCloudPrompt } from "./cloud-handoff-copy.js";
import { parseCloudPromptPreview } from "./cloud-prompt-preview.js";
import {
  activeCloudExecutionId,
  rememberSpecialistExecution,
} from "./cloud-handoff-state.js";
import { SpecialistExecutionChannel } from "./specialist-execution-channel.js";
import { showToast } from "./feedback.js";
import { element } from "./ui.js";

export function createManualSpecialistController({
  applySnapshot,
  availability,
  handleFailure,
  operationGate,
  setLocked,
  setStatus,
  validateSnapshot,
} = {}) {
  if (
    typeof applySnapshot !== "function" ||
    typeof availability !== "function" ||
    typeof handleFailure !== "function" ||
    typeof operationGate?.active !== "function" ||
    typeof operationGate?.begin !== "function" ||
    typeof operationGate?.finish !== "function" ||
    typeof setLocked !== "function" ||
    typeof setStatus !== "function" ||
    typeof validateSnapshot !== "function"
  ) {
    throw new TypeError("Manual specialist dependencies are incomplete.");
  }

  async function copyPrompt() {
    const prompt = element("cloudPromptOutput");
    if (!prompt.value) return;
    if (!parseCloudPromptPreview(prompt.value)) {
      element("copyCloudPromptButton").disabled = true;
      element("cloudTechnicalContract").open = true;
      setStatus(
        "Không thể xác minh bản xem trước. Hãy kiểm tra nội dung đầy đủ; sao chép tự động đã được khóa.",
        "error",
      );
      return;
    }
    try {
      if (typeof navigator.clipboard?.writeText !== "function") {
        element("cloudTechnicalContract").open = true;
      }
      await copyCompleteCloudPrompt(prompt);
      showToast(
        "Đã sao chép toàn bộ yêu cầu. Hãy dán vào AI bạn chọn rồi sao chép nguyên JSON trả về.",
      );
      setStatus(
        "Đã sao chép yêu cầu. Chưa có Cloud API nào được gọi tự động.",
        "success",
      );
      element("cloudResultInput").focus();
    } catch (_) {
      element("cloudTechnicalContract").open = true;
      setStatus(
        "Trình duyệt không cho sao chép tự động. Hãy chọn nội dung prompt và sao chép thủ công.",
        "error",
      );
      prompt.focus();
      prompt.select();
    }
  }

  async function submitResult() {
    if (operationGate.active() || !availability().manualAvailable) return;
    const executionId = activeCloudExecutionId();
    const rawResult = element("cloudResultInput").value.trim();
    if (!executionId || !rawResult) {
      setStatus("Hãy dán toàn bộ JSON AI trả về.", "error");
      element("cloudResultInput").focus();
      return;
    }
    if (!operationGate.begin()) return;
    setLocked();
    setStatus("Orchestrator đang kiểm tra kết quả…");
    try {
      const value = await api(
        `/orchestrator/cloud/handoffs/${executionId}/result`,
        {
          method: "POST",
          body: JSON.stringify({ raw_result: rawResult }),
        },
      );
      validateSnapshot(value, SpecialistExecutionChannel.MANUAL);
      element("cloudResultInput").value = "";
      rememberSpecialistExecution(
        value.execution_id,
        SpecialistExecutionChannel.MANUAL,
      );
      applySnapshot(value, SpecialistExecutionChannel.MANUAL);
      setLocked(true);
    } catch (error) {
      handleFailure(error, "Kết quả chưa được chấp nhận.");
      element("cloudResultInput").focus();
    } finally {
      operationGate.finish();
      setLocked();
    }
  }

  return Object.freeze({ copyPrompt, submitResult });
}
