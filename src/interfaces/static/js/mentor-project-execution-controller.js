import { api } from "./api.js";
import { rememberActiveSession } from "./session.js";
import {
  renderMentorProjectOptions,
  renderMentorProjectWorkflow,
  setMentorProjectExecutionHandler,
  setMentorProjectExecutionStatus,
} from "./mentor-project-execution-view.js";

const EXECUTION_ID_PATTERN = /^[0-9a-f]{32}$/u;
const STAGE_ID_PATTERN = /^p[1-8]$/u;
const FORBIDDEN_BROWSER_FIELDS = Object.freeze([
  "milestoneId",
  "milestone_id",
  "objective",
  "relationId",
  "relation_id",
  "sourceIdentity",
  "source_identity",
  "title",
  "todoId",
  "todo_id",
]);

function assertSafeSelection(value) {
  if (!value || FORBIDDEN_BROWSER_FIELDS.some((field) => field in value)) {
    throw new TypeError("Mentor → Project chỉ nhận selector an toàn.");
  }
  if (!EXECUTION_ID_PATTERN.test(value.executionId || "")) {
    throw new TypeError("Execution Mentor không hợp lệ.");
  }
}

function assertProject(value) {
  if (!Number.isInteger(value) || value <= 0) {
    throw new TypeError("Hãy chọn Project active/paused hiện có.");
  }
}

function assertStage(value) {
  if (!STAGE_ID_PATTERN.test(value || "")) {
    throw new TypeError("Stage Mentor không hợp lệ.");
  }
}

function assertActivity(value) {
  if (!Number.isInteger(value) || value < 0 || value > 7) {
    throw new TypeError("Activity Mentor không hợp lệ.");
  }
}

export function createMentorProjectExecutionController({
  approvalPort,
  apiRequest = api,
  mentorTodoController,
  onFailure,
  rememberSession = rememberActiveSession,
  view = {
    renderOptions: renderMentorProjectOptions,
    renderWorkflow: renderMentorProjectWorkflow,
    setHandler: setMentorProjectExecutionHandler,
    setStatus: setMentorProjectExecutionStatus,
  },
} = {}) {
  if (typeof approvalPort?.render !== "function") {
    throw new TypeError("Mentor → Project cần platform approval port.");
  }
  if (
    typeof apiRequest !== "function" ||
    typeof mentorTodoController?.stage !== "function" ||
    typeof rememberSession !== "function" ||
    typeof view?.renderOptions !== "function" ||
    typeof view?.renderWorkflow !== "function" ||
    typeof view?.setHandler !== "function" ||
    typeof view?.setStatus !== "function"
  ) {
    throw new TypeError("Mentor → Project thiếu dependency bắt buộc.");
  }
  const reportFailure = typeof onFailure === "function" ? onFailure : () => {};
  let initialized = false;

  async function execute(value = {}) {
    try {
      assertSafeSelection(value);
      const { action, executionId } = value;
      if (action === "load_projects") {
        const [active, paused] = await Promise.all([
          apiRequest("/projects?status=active&limit=50&offset=0"),
          apiRequest("/projects?status=paused&limit=50&offset=0"),
        ]);
        view.renderOptions([
          ...(Array.isArray(active?.items) ? active.items : []),
          ...(Array.isArray(paused?.items) ? paused.items : []),
        ]);
        return;
      }

      assertProject(value.projectId);
      const base =
        `/orchestrator/cloud/handoffs/${encodeURIComponent(executionId)}` +
        "/mentor-project-execution";
      if (action === "load_workflow") {
        view.setStatus("Đang recompute workflow từ dữ liệu canonical…");
        view.renderWorkflow(await apiRequest(`${base}?project_id=${value.projectId}`));
        return;
      }

      assertStage(value.stageId);
      if (action === "stage_todo") {
        assertActivity(value.activityIndex);
        await mentorTodoController.stage({
          executionId,
          selections: [
            {
              stage_id: value.stageId,
              activity_index: value.activityIndex,
              due_at: null,
            },
          ],
        });
        view.setStatus(
          "Todo preview đang chờ duyệt. Wizard sẽ không tự chạy relation; hãy duyệt hoặc từ chối rồi bấm làm mới.",
          "success",
        );
        return;
      }

      let payload;
      if (action === "stage_milestone") {
        if (
          !Number.isInteger(value.sequence) ||
          value.sequence < 1 ||
          value.sequence > 10_000 ||
          ![null, "string", "undefined"].includes(
            value.dueAt === null ? null : typeof value.dueAt,
          ) ||
          (typeof value.dueAt === "string" && value.dueAt.length > 64)
        ) {
          throw new TypeError("Tùy chọn milestone không hợp lệ.");
        }
        payload = {
          action: "create_project_milestone",
          project_id: value.projectId,
          stage_id: value.stageId,
          sequence: value.sequence,
        };
        if (typeof value.dueAt === "string" && value.dueAt) {
          payload.due_at = value.dueAt;
        }
      } else if (action === "stage_relation") {
        assertActivity(value.activityIndex);
        payload = {
          action: "link_todo_to_project",
          project_id: value.projectId,
          stage_id: value.stageId,
          activity_index: value.activityIndex,
        };
      } else {
        throw new TypeError("Hành động Mentor → Project không hợp lệ.");
      }

      const data = await apiRequest(`${base}/actions`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (data.status !== "approval_required") {
        view.setStatus(
          data.status === "already_linked"
            ? "Relation đã tồn tại; không tạo approval trùng."
            : "Milestone đã được import; không tạo approval trùng.",
          "success",
        );
        return;
      }
      rememberSession(data.session_id, "local_assistant");
      approvalPort.render([data.pending_approval], { focus: true });
      view.setStatus(
        "Exact preview đang chờ duyệt. Wizard sẽ không tự chạy bước kế tiếp; hãy duyệt hoặc từ chối rồi bấm làm mới.",
        "success",
      );
    } catch (error) {
      view.setStatus(`Không thể tiếp tục Mentor → Project: ${error.message}`, "error");
      reportFailure(error);
    }
  }

  function initialize() {
    if (initialized) return false;
    initialized = true;
    view.setHandler(execute);
    return true;
  }

  return Object.freeze({ execute, initialize });
}
