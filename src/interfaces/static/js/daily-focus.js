import {
  DAILY_FOCUS_OUTCOMES,
  DAILY_FOCUS_STORAGE_KEY,
  closeDailyFocusDay,
  currentBrowserTimezone,
  findDailyFocusDay,
  localDateForTimestamp,
  mergeDailyFocusStates,
  oldestPendingDailyFocusCredit,
  pendingDailyFocusCredit,
  recordDailyFocusCompletion,
  setDailyFocusPlan,
  summarizeDailyFocusDay,
} from "./daily-focus-state.js";
import {
  resolveDailyFocusCheckIn,
} from "./daily-focus-actions.js";
import {
  loadDailyFocusState,
  saveDailyFocusState,
} from "./daily-focus-storage.js";
import {
  aggregateDailyFocusReport,
} from "./daily-focus-report.js";
import {
  subscribeFocusSessionCompletions,
} from "./focus-session-events.js";
import {
  bindDailyFocusView,
  readDailyCloseInput,
  readDailyFocusCheckInNote,
  readDailyFocusPlanInput,
  readProgressReportInput,
  renderDailyFocusView,
} from "./daily-focus-view.js";

let dailyState = loadDailyFocusState().state;
let storageAvailable = true;
let initialized = false;
let candidates = new Map();
let startFocus = async () => ({ started: false, reason: "not_initialized" });
let requestTodoCompletion = async () => ({
  submitted: false,
  reason: "not_initialized",
});
let focusSessionIsActive = () => false;
let timezone = currentBrowserTimezone();
let localDate = localDateForTimestamp(Date.now(), timezone);
let reportPeriod = "week";
let reportAnchor = localDate;
const status = {
  daily: "",
  checkIn: "",
  close: "",
  report:
    "Báo cáo dựa trên focus và check-in tự khai trong browser này; " +
    "không phải lịch sử hoàn thành Todo chính thức.",
};

function generateMutationId(prefix) {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return (
    `${prefix}-${Date.now().toString(36)}-` +
    Math.random().toString(36).slice(2, 12)
  );
}

function persist(nextState) {
  const saved = saveDailyFocusState(nextState);
  dailyState = saved.state;
  storageAvailable = saved.persisted;
  if (!saved.persisted) {
    status.daily =
      saved.reason === "unsupported_version"
        ? "Có dữ liệu Daily Focus từ phiên bản mới hơn; bản này không ghi đè."
        : "localStorage không khả dụng; thay đổi chỉ còn trong tab này.";
  }
  return saved;
}

function currentDaySummary(now = Date.now()) {
  return summarizeDailyFocusDay(
    dailyState,
    localDate,
    timezone,
    now,
  );
}

function focusIsActive() {
  try {
    return focusSessionIsActive() === true;
  } catch (_) {
    return true;
  }
}

function render(now = Date.now()) {
  const today = currentDaySummary(now);
  renderDailyFocusView({
    timezone,
    localDate,
    candidates: [...candidates.values()],
    today,
    pendingCredit: oldestPendingDailyFocusCredit(dailyState, now),
    focusActive: focusIsActive(),
    reportPeriod,
    reportAnchor,
    report: aggregateDailyFocusReport(dailyState, {
      period: reportPeriod,
      anchorDate: reportAnchor,
      timezone,
      now,
    }),
    status: {
      ...status,
      daily: storageAvailable
        ? status.daily
        : status.daily ||
          "localStorage không khả dụng; dữ liệu chỉ còn trong tab này.",
    },
  });
}

function refreshLocalDate(now = Date.now()) {
  const nextTimezone = currentBrowserTimezone();
  const nextDate = localDateForTimestamp(now, nextTimezone);
  if (nextTimezone === timezone && nextDate === localDate) return false;
  timezone = nextTimezone;
  localDate = nextDate;
  reportAnchor = localDate;
  status.daily = "Đã chuyển sang ngày local mới; không tự kế thừa kế hoạch cũ.";
  status.checkIn = "";
  status.close = "";
  return true;
}

function selectedCandidate(value) {
  const todoId = Number(value);
  return Number.isSafeInteger(todoId) ? candidates.get(todoId) ?? null : null;
}

function savePlan() {
  refreshLocalDate();
  const input = readDailyFocusPlanInput();
  const todo = selectedCandidate(input.todoId);
  if (todo === null) {
    status.daily = "Hãy chọn một Todo active.";
    render();
    return;
  }
  const result = setDailyFocusPlan(
    dailyState,
    {
      timezone,
      todoId: todo.id,
      todoTitle: todo.title,
      nextAction: input.nextAction,
      targetSessions: input.targetSessions,
      mutationId: generateMutationId("plan"),
    },
  );
  if (!result.changed) {
    status.daily =
      result.reason === "day_closed"
        ? "Ngày đã đóng nên kế hoạch không còn được sửa."
        : "Hãy nhập một hành động tiếp theo cụ thể (tối đa 500 ký tự).";
    render();
    return;
  }
  const saved = persist(result.state);
  if (saved.persisted) {
    status.daily =
      "Đã lưu trọng tâm hôm nay trong browser và đồng bộ với Focus Session khi bắt đầu.";
  }
  render();
}

async function beginPlanFocus() {
  refreshLocalDate();
  const day = findDailyFocusDay(dailyState, localDate, timezone);
  if (day === null || day.close !== null) {
    status.daily =
      day?.close !== null && day !== null
        ? "Ngày đã đóng; không thể bắt đầu từ kế hoạch này."
        : "Hãy lưu trọng tâm hôm nay trước.";
    render();
    return;
  }
  if (!candidates.has(day.plan.todoId)) {
    status.daily =
      "Todo trong kế hoạch không còn active; hãy cập nhật trọng tâm.";
    render();
    return;
  }
  const result = await startFocus(day.plan.todoId);
  const messages = {
    started: "Đã bắt đầu phiên focus cho trọng tâm hôm nay.",
    focus_running: "Một phiên focus đang chạy.",
    break_running: "Đang trong giờ nghỉ; hãy kết thúc hoặc chờ hết giờ nghỉ.",
    break_ready: "Giờ nghỉ đang sẵn sàng; hãy nghỉ trước phiên focus kế tiếp.",
    focus_active: "Một Focus Session khác đang hoạt động.",
    todo_unavailable: "Todo không còn active.",
    todos_not_loaded: "Danh sách Todo chưa tải xong.",
    not_initialized: "Pomodoro chưa sẵn sàng.",
  };
  status.daily =
    messages[result?.reason] ??
    (result?.started
      ? messages.started
      : "Chưa thể bắt đầu Pomodoro; hãy kiểm tra trạng thái hiện tại.");
  render();
}

function handleFocusCompletion(event) {
  const completionTimezone = currentBrowserTimezone();
  const result = recordDailyFocusCompletion(
    dailyState,
    event.record,
    completionTimezone,
  );
  if (!result.changed) return;
  const saved = persist(result.state);
  status.checkIn =
    saved.persisted
      ? "Phiên đã được ghi local. Chọn một kết quả để hoàn tất check-in."
      : "Phiên có trong tab này nhưng chưa lưu được vào localStorage.";
  refreshLocalDate();
  render();
}

async function checkIn(outcome) {
  refreshLocalDate();
  const pending = oldestPendingDailyFocusCredit(dailyState);
  if (pending === null) return;
  const result = await resolveDailyFocusCheckIn(
    dailyState,
    {
      phaseId: pending.id,
      outcome,
      note: readDailyFocusCheckInNote(),
      todoId: pending.todoId,
      todoAvailable:
        pending.todoId !== null && candidates.has(pending.todoId),
    },
    { onRequestTodoCompletion: requestTodoCompletion },
  );
  if (!result.changed) {
    const messages = {
      todo_unavailable:
        "Todo không còn active; không thể gửi yêu cầu hoàn thành.",
      completion_request_failed:
        "Chat chưa nhận được yêu cầu; check-in vẫn được giữ để bạn thử lại.",
    };
    status.checkIn =
      messages[result.reason] ??
      "Check-in không hợp lệ hoặc đã được xử lý ở tab khác.";
    render();
    return;
  }
  const saved = persist(result.state);
  const messages = {
    [DAILY_FOCUS_OUTCOMES.progress]:
      "Đã ghi nhận tiến triển của phiên.",
    [DAILY_FOCUS_OUTCOMES.blocked]:
      "Đã ghi nhận vướng mắc để hiện trong báo cáo.",
    [DAILY_FOCUS_OUTCOMES.continue]:
      "Đã ghi nhận cần thêm một phiên; Pomodoro không tự khởi động.",
    [DAILY_FOCUS_OUTCOMES.completionRequested]:
      "Đã chuyển yêu cầu sang chat; Todo chỉ đổi sau khi bạn duyệt.",
  };
  status.checkIn = saved.persisted
    ? messages[outcome] ?? "Đã lưu check-in."
    : "Check-in chỉ còn trong tab này vì localStorage không khả dụng.";
  status.daily = status.checkIn;
  render();
}

function closeDay() {
  refreshLocalDate();
  const pending = pendingDailyFocusCredit(
    dailyState,
    localDate,
    timezone,
  );
  if (pending !== null) {
    status.close =
      "Hãy xử lý check-in đang chờ trước khi đóng ngày.";
    render();
    return;
  }
  const input = readDailyCloseInput();
  const result = closeDailyFocusDay(dailyState, {
    timezone,
    id: generateMutationId("close"),
    reflection: input.reflection,
    nextStep: input.nextStep,
    activeFocus: focusIsActive(),
  });
  if (!result.changed) {
    const messages = {
      missing_plan: "Hãy lưu trọng tâm hôm nay trước khi đóng ngày.",
      already_closed: "Ngày hôm nay đã được đóng.",
      focus_active: "Hãy kết thúc hoặc đặt lại phiên focus trước khi đóng ngày.",
      pending_check_ins: "Hãy xử lý check-in hôm nay trước khi đóng ngày.",
      invalid_close: "Hãy ghi một tiến triển cụ thể trước khi đóng ngày.",
    };
    status.close = messages[result.reason] ?? "Chưa thể đóng ngày.";
    render();
    return;
  }
  if (
    !window.confirm(
      "Đóng ngày hôm nay? Kế hoạch sẽ được khóa, nhưng không Todo nào bị tự động thay đổi.",
    )
  ) {
    status.close = "Đã giữ ngày ở trạng thái mở.";
    render();
    return;
  }
  const saved = persist(result.state);
  status.close = saved.persisted
    ? "Đã đóng ngày. Không Todo nào bị tự động hoàn thành, dời hoặc xóa."
    : "Ngày đã đóng trong tab này nhưng chưa lưu được vào localStorage.";
  render();
}

function changeReport() {
  const requested = readProgressReportInput();
  if (["week", "month"].includes(requested.period)) {
    reportPeriod = requested.period;
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(requested.anchorDate)) {
    reportAnchor = requested.anchorDate;
  }
  render();
}

function synchronizeFromStorage(event) {
  if (event.key !== DAILY_FOCUS_STORAGE_KEY) return;
  const loaded = loadDailyFocusState();
  if (loaded.reason === "unsupported_version") {
    storageAvailable = false;
    status.daily =
      "Có dữ liệu Daily Focus từ phiên bản mới hơn; bản này không ghi đè.";
    render();
    return;
  }
  const merged = mergeDailyFocusStates(dailyState, loaded.state);
  const repaired = saveDailyFocusState(merged);
  dailyState = repaired.state;
  storageAvailable = loaded.storageAvailable;
  if (!repaired.persisted) storageAvailable = false;
  status.daily = repaired.persisted
    ? "Đã đồng bộ và hòa giải Daily Focus từ tab dashboard khác."
    : "Đã nhận thay đổi từ tab khác nhưng chưa ghi lại được localStorage.";
  refreshLocalDate();
  render();
}

function refreshDateIfNeeded() {
  if (refreshLocalDate()) render();
}

export function updateDailyFocusTodoOptions(items) {
  candidates = new Map(
    (Array.isArray(items) ? items : [])
      .filter(
        (todo) =>
          Number.isSafeInteger(Number(todo?.id)) &&
          Number(todo.id) > 0 &&
          typeof todo.title === "string" &&
          todo.title.trim(),
      )
      .map((todo) => [
        Number(todo.id),
        Object.freeze({
          id: Number(todo.id),
          title: todo.title.trim().slice(0, 256),
        }),
      ]),
  );
  if (initialized) render();
}

export function initializeDailyFocus({
  onStartFocus,
  onRequestTodoCompletion,
  isFocusSessionActive,
}) {
  if (initialized) return;
  initialized = true;
  if (typeof onStartFocus === "function") startFocus = onStartFocus;
  if (typeof onRequestTodoCompletion === "function") {
    requestTodoCompletion = onRequestTodoCompletion;
  }
  if (typeof isFocusSessionActive === "function") {
    focusSessionIsActive = isFocusSessionActive;
  }
  const loaded = loadDailyFocusState();
  dailyState = loaded.state;
  storageAvailable = loaded.storageAvailable;
  if (loaded.reason === "unsupported_version") {
    status.daily =
      "Có dữ liệu Daily Focus từ phiên bản mới hơn; bản này không ghi đè.";
  } else if (!loaded.storageAvailable) {
    status.daily =
      "localStorage không khả dụng; dữ liệu chỉ còn trong tab này.";
  }
  subscribeFocusSessionCompletions(handleFocusCompletion);
  bindDailyFocusView({
    onSavePlan: savePlan,
    onStartFocus: () => {
      void beginPlanFocus();
    },
    onCheckIn: (outcome) => {
      void checkIn(outcome);
    },
    onCloseDay: closeDay,
    onReportChange: changeReport,
  });
  window.addEventListener("storage", synchronizeFromStorage);
  window.addEventListener("pageshow", refreshDateIfNeeded);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshDateIfNeeded();
  });
  window.setInterval(refreshDateIfNeeded, 60_000);
  render();
}
