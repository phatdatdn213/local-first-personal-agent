import { api } from "./api.js";
import { rememberActiveSession } from "./session.js";
import {
  setMentorTodoProposalHandler,
  setMentorTodoProposalStatus,
  showMentorTodoProposalPreview,
} from "./mentor-todo-view.js";

const EXECUTION_ID_PATTERN = /^[0-9a-f]{32}$/u;
const STAGE_ID_PATTERN = /^p[1-8]$/u;
const MAX_PROPOSALS = 8;

function normalizedSelections(value) {
  if (!Array.isArray(value) || value.length < 1 || value.length > MAX_PROPOSALS) {
    throw new TypeError("Danh sách hoạt động Mentor không hợp lệ.");
  }
  return value.map((selection) => {
    const keys = Object.keys(selection || {}).sort();
    if (
      !keys.every((key) => ["activity_index", "due_at", "stage_id"].includes(key)) ||
      !STAGE_ID_PATTERN.test(selection?.stage_id || "") ||
      !Number.isInteger(selection?.activity_index) ||
      selection.activity_index < 0 ||
      selection.activity_index > 7 ||
      ![null, "string", "undefined"].includes(
        selection?.due_at === null ? null : typeof selection?.due_at,
      ) ||
      (typeof selection?.due_at === "string" && selection.due_at.length > 64)
    ) {
      throw new TypeError("Identity hoạt động Mentor không hợp lệ.");
    }
    return Object.freeze({
      stage_id: selection.stage_id,
      activity_index: selection.activity_index,
      due_at:
        typeof selection.due_at === "string" && selection.due_at
          ? selection.due_at
          : null,
    });
  });
}

export function createMentorTodoController({
  approvalPort,
  apiRequest = api,
  onFailure,
  rememberSession = rememberActiveSession,
  view = {
    setHandler: setMentorTodoProposalHandler,
    setStatus: setMentorTodoProposalStatus,
    showPreview: showMentorTodoProposalPreview,
  },
} = {}) {
  if (typeof approvalPort?.render !== "function") {
    throw new TypeError("Mentor → Todo cần platform approval port.");
  }
  if (
    typeof apiRequest !== "function" ||
    typeof rememberSession !== "function" ||
    typeof view?.setHandler !== "function" ||
    typeof view?.setStatus !== "function" ||
    typeof view?.showPreview !== "function"
  ) {
    throw new TypeError("Mentor → Todo thiếu dependency bắt buộc.");
  }
  const reportFailure = typeof onFailure === "function" ? onFailure : () => {};
  let initialized = false;

  async function stage({ executionId, selections } = {}) {
    if (!EXECUTION_ID_PATTERN.test(executionId || "")) {
      throw new TypeError("Execution Mentor không hợp lệ.");
    }
    const exactSelections = normalizedSelections(selections);
    const data = await apiRequest(
      `/orchestrator/cloud/handoffs/${encodeURIComponent(executionId)}/mentor-todo-proposals`,
      {
        method: "POST",
        body: JSON.stringify({ selections: exactSelections }),
      },
    );
    rememberSession(data.session_id, "local_assistant");
    const approvals = Array.isArray(data.pending_approvals)
      ? data.pending_approvals
      : [];
    approvalPort.render(approvals, { focus: approvals.length > 0 });
    return Object.freeze({ approvals, data });
  }

  async function propose(value) {
    view.setStatus("Đang tạo bản xem trước code-owned…");
    try {
      const { approvals, data } = await stage(value);
      view.showPreview(data.proposals);
      view.setStatus(
        `${approvals.length} Todo đang chờ bạn duyệt trong mục Hành động. Chưa có dữ liệu nào bị thay đổi.`,
        "success",
      );
      return data;
    } catch (error) {
      view.setStatus(`Không thể tạo đề xuất Todo: ${error.message}`, "error");
      reportFailure(error);
      return null;
    }
  }

  function initialize() {
    if (initialized) return false;
    initialized = true;
    view.setHandler(propose);
    return true;
  }

  return Object.freeze({ initialize, propose, stage });
}
