import { subscribeFocusSessionEnds } from "./focus-session-events.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260916-todo-preview-1";
import {
  fetchActivityProjects,
  fetchActivityReview,
  fetchActivitySchema,
  stageActivityAction,
} from "./features/activity-history/requests.js?v=20260829-phase23-daily-work-4";
import {
  renderActivityCoverage,
  renderActivityFocusDraft,
  renderActivityProjects,
  renderActivityReview,
  setActivityPermissions,
} from "./activity-history-view.js";
import { rememberActiveSession } from "./session.js";
import { element } from "./ui.js";

const DEFAULT_REQUESTS = Object.freeze({
  fetchProjects: fetchActivityProjects,
  fetchReview: fetchActivityReview,
  fetchSchema: fetchActivitySchema,
  stageAction: stageActivityAction,
});

function browserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch (_) {
    return "UTC";
  }
}

function localDate(timestamp, timezone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(timestamp));
  const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function positiveValue(id) {
  const value = Number(element(id).value);
  return Number.isInteger(value) && value > 0 ? value : null;
}

export function createActivityHistoryController({
  approvalPort,
  onFailure = () => {},
  requests = DEFAULT_REQUESTS,
  requestAllowed = dashboardRequestAllowed,
} = {}) {
  if (typeof approvalPort?.render !== "function") {
    throw new TypeError("Activity History cần platform approval port.");
  }
  const timezone = browserTimezone();
  const readAllowed =
    requestAllowed("/activity-history/schema-status", { method: "GET" }) &&
    requestAllowed("/activity-history/review", { method: "GET" });
  const writeAllowed = requestAllowed("/activity-history/actions", {
    method: "POST",
  });
  let ready = false;
  let pendingDraft = null;
  let loading = false;
  let initialized = false;
  let unsubscribeFocusEnds = null;
  const cleanupCallbacks = [];

  function setStatus(message, kind = "") {
    const status = element("activityHistoryStatus");
    status.textContent = String(message || "");
    status.dataset.kind = kind;
  }

  function listen(target, eventName, callback) {
    target.addEventListener(eventName, callback);
    cleanupCallbacks.push(() => target.removeEventListener(eventName, callback));
  }

  async function stageAction(payload) {
    if (!initialized || !ready || !writeAllowed || loading) return false;
    loading = true;
    setStatus("Đang chuẩn bị bản xem trước; dữ liệu chưa thay đổi…");
    try {
      const data = await requests.stageAction(payload);
      rememberActiveSession(data.session_id, "local_assistant");
      approvalPort.captureSource?.("activity-history", element("activityHistory"));
      approvalPort.render([data.pending_approval]);
      setStatus(
        "Bản xem trước đã vào mục Hành động. Dữ liệu chỉ được lưu sau khi bạn duyệt.",
        "success",
      );
      return true;
    } catch (error) {
      setStatus(`Không thể tạo đề xuất hoạt động: ${error.message}`, "error");
      onFailure(error);
      return false;
    } finally {
      loading = false;
    }
  }

  async function loadReview() {
    if (!initialized || !ready) return false;
    const draft = pendingDraft;
    const report = await requests.fetchReview({
      period: element("activityReviewPeriod").value,
      anchorDate: element("activityReviewAnchor").value,
      timezone,
      ...(draft ? { focusSessionId: draft.id } : {}),
    });
    if (draft && pendingDraft === draft && report.focus_session_recorded === true) {
      pendingDraft = null;
      element("activityReflection").value = "";
      renderActivityFocusDraft(null);
    }
    renderActivityReview(report);
    return true;
  }

  async function refresh({ background = false } = {}) {
    if (!initialized) {
      throw new Error("Activity History controller is not initialized.");
    }
    if (!readAllowed) {
      setActivityPermissions({ readEnabled: false, writeEnabled: false });
      setStatus("Access profile hiện tại chưa mở báo cáo hoạt động.", "warning");
      return false;
    }
    try {
      const schema = await requests.fetchSchema();
      ready = schema.ready === true;
      renderActivityCoverage(schema);
      setActivityPermissions({
        readEnabled: ready,
        writeEnabled: ready && writeAllowed,
      });
      if (!ready) {
        setStatus(
          "Lịch sử hoạt động chưa được chuẩn bị; báo cáo chưa thể sử dụng.",
          "warning",
        );
        return false;
      }
      if (writeAllowed) {
        const [projects] = await Promise.all([
          requests.fetchProjects(),
          loadReview(),
        ]);
        renderActivityProjects(projects.items);
      } else {
        renderActivityProjects([]);
        await loadReview();
      }
      if (!background) setStatus("Lịch sử hoạt động đã được tải.", "success");
      return true;
    } catch (error) {
      setStatus(`Không thể tải lịch sử hoạt động: ${error.message}`, "error");
      onFailure(error);
      return false;
    }
  }

  function handleFocusSessionEnd(event) {
    if (!writeAllowed) return;
    pendingDraft = event.record;
    renderActivityFocusDraft(pendingDraft);
    setStatus(
      "Phiên tập trung vừa kết thúc. Thêm ghi chú rồi xem trước nếu muốn lưu.",
      "warning",
    );
  }

  function handleSaveFocus() {
    if (pendingDraft === null) return;
    void stageAction({
      action: "record_focus_session",
      session_id: pendingDraft.id,
      local_date: localDate(pendingDraft.completedAt, timezone),
      timezone,
      todo_id: pendingDraft.todoId,
      project_id: positiveValue("activityProjectSelect"),
      started_at: new Date(pendingDraft.startedAt).toISOString(),
      ended_at: new Date(pendingDraft.completedAt).toISOString(),
      duration_seconds: pendingDraft.durationSeconds,
      end_status: pendingDraft.endStatus,
      reflection: element("activityReflection").value,
    });
  }

  function handleSaveDailyTarget() {
    const targetSessions = positiveValue("dailyTargetSessions");
    if (targetSessions === null || targetSessions > 24) {
      setStatus("Mục tiêu phải từ 1 đến 24 phiên.", "error");
      return;
    }
    void stageAction({
      action: "set_daily_focus_target",
      local_date: element("dailyTargetDate").value,
      timezone,
      target_sessions: targetSessions,
    });
  }

  function handleReviewRefresh() {
    void loadReview().catch((error) => {
      setStatus(`Không thể tải báo cáo: ${error.message}`, "error");
      onFailure(error);
    });
  }

  function handleClearDailyTarget() {
    void stageAction({
      action: "clear_daily_focus_target",
      local_date: element("dailyTargetDate").value,
      timezone,
    });
  }

  function initialize() {
    if (initialized) return false;
    if (writeAllowed) {
      listen(element("saveActivityFocusButton"), "click", handleSaveFocus);
      listen(element("saveDailyTargetButton"), "click", handleSaveDailyTarget);
      listen(element("clearDailyTargetButton"), "click", handleClearDailyTarget);
    }
    listen(element("refreshActivityReviewButton"), "click", handleReviewRefresh);
    listen(element("activityReviewPeriod"), "change", handleReviewRefresh);
    listen(element("activityReviewAnchor"), "change", handleReviewRefresh);
    if (writeAllowed) {
      unsubscribeFocusEnds = subscribeFocusSessionEnds(handleFocusSessionEnd);
    }
    const today = localDate(Date.now(), timezone);
    element("dailyTargetDate").value = today;
    element("activityReviewAnchor").value = today;
    renderActivityFocusDraft(null);
    setActivityPermissions({ readEnabled: false, writeEnabled: false });
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    while (cleanupCallbacks.length) cleanupCallbacks.pop()();
    if (typeof unsubscribeFocusEnds === "function") unsubscribeFocusEnds();
    unsubscribeFocusEnds = null;
    ready = false;
    pendingDraft = null;
    loading = false;
    initialized = false;
    return true;
  }

  return Object.freeze({
    destroy,
    initialize,
    loadReview,
    refresh,
    stageAction,
    timezone,
  });
}
