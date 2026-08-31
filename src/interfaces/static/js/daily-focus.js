import {
  COMPAT_DAILY_FOCUS_STORAGE_KEY,
  DAILY_FOCUS_OUTCOMES,
  DAILY_FOCUS_STORAGE_KEY,
  LEGACY_DAILY_FOCUS_STORAGE_KEY,
  PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
  allocateDailyFocusRun,
  closeDailyFocusDay,
  completeDailyFocusRunBreak,
  currentBrowserTimezone,
  endIncompleteDailyFocusRun,
  findDailyFocusDay,
  findIncompleteDailyFocusRun,
  localDateForTimestamp,
  mergeDailyFocusStates,
  oldestPendingDailyFocusCredit,
  pendingDailyFocusCredit,
  recordDailyFocusCompletion,
  setDailyFocusPlan,
  summarizeDailyFocusDay,
  updateDailyFocusNextAction,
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
  POMODORO_EVENTS,
  subscribePomodoroEvents,
} from "./pomodoro-events.js";
import { POMODORO_MODES } from "./pomodoro-state.js";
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
let readAutoRunActive = () => false;
let readAutoRunAwaitingBreak = () => false;
let timezone = currentBrowserTimezone();
let localDate = localDateForTimestamp(Date.now(), timezone);
let reportPeriod = "week";
let reportAnchor = localDate;
let unsubscribeFocusCompletion = null;
let unsubscribePomodoro = null;
let unbindView = null;
let dateTimerId = null;
const status = {
  daily: "",
  checkIn: "",
  close: "",
  report:
    "Báo cáo dựa trên focus và check-in tự khai trong browser này; " +
    "không phải lịch sử hoàn thành việc chính thức.",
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
        ? "Có kế hoạch từ bản mới hơn; bản này không ghi đè."
        : "Không lưu được trong trình duyệt; thay đổi chỉ còn ở tab này.";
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

export function getDailyFocusSnapshot(now = Date.now()) {
  return Object.freeze({
    localDate,
    storageAvailable,
    summary: Object.freeze(currentDaySummary(now)),
    timezone,
  });
}

function focusIsActive() {
  try {
    return focusSessionIsActive() === true;
  } catch (_) {
    return true;
  }
}

function autoRunIsActive() {
  try {
    return readAutoRunActive() === true;
  } catch (_) {
    return true;
  }
}

function autoRunIsAwaitingBreak() {
  try {
    return readAutoRunAwaitingBreak() === true;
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
    autoRunActive: autoRunIsActive(),
    autoRunAwaitingBreak: autoRunIsAwaitingBreak(),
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
          "Không lưu được trong trình duyệt; dữ liệu chỉ còn ở tab này.",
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
  status.daily = "Đã sang ngày mới; không tự dùng lại kế hoạch cũ.";
  status.checkIn = "";
  status.close = "";
  return true;
}

function selectedCandidate(value) {
  const todoId = Number(value);
  return Number.isSafeInteger(todoId) ? candidates.get(todoId) ?? null : null;
}

function updateCurrentGoal(nextAction, now = Date.now()) {
  return updateDailyFocusNextAction(
    dailyState,
    {
      timezone,
      nextAction,
      mutationId: generateMutationId("goal"),
    },
    now,
  );
}

function replacePlanDraft(input, now = Date.now()) {
  const todo = selectedCandidate(input.todoId);
  if (todo === null) {
    return { state: dailyState, changed: false, reason: "todo_unavailable" };
  }
  return setDailyFocusPlan(
    dailyState,
    {
      timezone,
      todoId: todo.id,
      todoTitle: todo.title,
      nextAction: input.nextAction,
      targetSessions: input.targetSessions,
      mutationId: generateMutationId("plan"),
    },
    now,
  );
}

function savePlan() {
  const now = Date.now();
  refreshLocalDate(now);
  const input = readDailyFocusPlanInput();
  const today = currentDaySummary(now);
  const goalOnly = autoRunIsActive() || today.currentRun !== null;
  const result = goalOnly
    ? updateCurrentGoal(input.nextAction, now)
    : replacePlanDraft(input, now);
  if (!result.changed) {
    const messages = {
      day_closed: "Ngày đã đóng nên kế hoạch không còn được sửa.",
      missing_plan: "Hãy lưu trọng tâm hôm nay trước.",
      todo_unavailable: "Hãy chọn một việc đang làm.",
      run_incomplete:
        "Đợt hiện tại chưa xong; chỉ có thể đổi mục tiêu cụ thể.",
      invalid_plan:
        "Hãy nhập một mục tiêu cụ thể và chọn từ 1 đến 4 phiên.",
    };
    status.daily =
      messages[result.reason] ??
      "Hãy nhập một hành động tiếp theo cụ thể (tối đa 500 ký tự).";
    render();
    return;
  }
  const saved = persist(result.state);
  if (saved.persisted) {
    status.daily =
      goalOnly
        ? "Đã cập nhật mục tiêu; số phiên của đợt hiện tại được giữ nguyên."
        : "Đã lưu trọng tâm và số phiên cho lần chạy kế tiếp.";
  }
  render();
}

async function beginPlanFocus() {
  const now = Date.now();
  refreshLocalDate(now);
  if (autoRunIsActive()) {
    status.daily = "Chuỗi tập trung đang chạy.";
    render();
    return;
  }
  let day = findDailyFocusDay(dailyState, localDate, timezone, now);
  if (day !== null && day.close !== null) {
    status.daily =
      "Ngày đã đóng; không thể bắt đầu từ kế hoạch này.";
    render();
    return;
  }
  const input = readDailyFocusPlanInput();
  let today = currentDaySummary(now);
  let run = today.currentRun;
  if (run === null) {
    const planned = replacePlanDraft(input, now);
    if (!planned.changed) {
      const messages = {
        todo_unavailable: "Hãy chọn một việc đang làm.",
        day_closed: "Ngày đã đóng; không thể tạo đợt mới.",
        invalid_plan:
          "Hãy nhập mục tiêu cụ thể và chọn từ 1 đến 4 phiên.",
      };
      status.daily =
        messages[planned.reason] ?? "Chưa thể lưu kế hoạch cho lần chạy này.";
      render();
      return;
    }
    persist(planned.state);
    const allocated = allocateDailyFocusRun(
      dailyState,
      { timezone, id: generateMutationId("daily-run") },
      now,
    );
    if (!allocated.changed && allocated.reason !== "run_incomplete") {
      status.daily =
        allocated.reason === "day_closed"
          ? "Ngày đã đóng; không thể tạo đợt mới."
          : "Chưa thể tạo đợt mới.";
      render();
      return;
    }
    if (allocated.changed) persist(allocated.state);
    today = currentDaySummary(now);
    run = findIncompleteDailyFocusRun(
      dailyState,
      localDate,
      timezone,
      now,
    );
    day = findDailyFocusDay(dailyState, localDate, timezone, now);
  } else if (input.nextAction.trim() !== day?.plan.nextAction) {
    const updatedGoal = updateCurrentGoal(input.nextAction, now);
    if (!updatedGoal.changed) {
      status.daily =
        "Hãy nhập một mục tiêu cụ thể trước khi tiếp tục đợt hiện tại.";
      render();
      return;
    }
    persist(updatedGoal.state);
    day = findDailyFocusDay(dailyState, localDate, timezone, now);
  }
  if (run === null || day === null) {
    status.daily = "Không tìm thấy đợt cần chạy.";
    render();
    return;
  }
  if (!candidates.has(run.todoId)) {
    status.daily =
      "Việc của đợt đang chờ không còn được thực hiện; chưa thể tiếp tục.";
    render();
    return;
  }
  today = currentDaySummary(now);
  const autoRunFocusSessions = run.remainingSessions;
  const result = await startFocus({
    todoId: run.todoId,
    autoRunId: run.id,
    autoRunFocusSessions,
    targetSessions: today.targetSessions,
    completedSessions: today.plannedSessions,
  });
  const messages = {
    started:
      `Đã bắt đầu chuỗi tự động ${autoRunFocusSessions} phiên ` +
      `còn lại; mỗi phiên gồm tập trung và nghỉ. ` +
      `Tổng hôm nay là ${today.targetSessions} phiên.`,
    auto_run_active: "Chuỗi tập trung đang chạy.",
    focus_running: "Một phần tập trung đang chạy.",
    break_running: "Đang trong giờ nghỉ; hãy kết thúc hoặc chờ hết giờ nghỉ.",
    break_ready: "Giờ nghỉ đang sẵn sàng; hãy nghỉ trước phần tập trung kế tiếp.",
    focus_active: "Một phiên tập trung khác đang hoạt động.",
    todo_unavailable: "Việc không còn được thực hiện.",
    todos_not_loaded: "Danh sách việc chưa tải xong.",
    not_initialized: "Pomodoro chưa sẵn sàng.",
  };
  status.daily =
    messages[result?.reason] ??
    (result?.started
      ? messages.started
      : "Chưa thể bắt đầu Pomodoro; hãy kiểm tra trạng thái hiện tại.");
  render();
}

function endCurrentRun() {
  const now = Date.now();
  refreshLocalDate(now);
  const today = currentDaySummary(now);
  const run = today.currentRun;
  if (run === null) {
    status.daily = "Không còn đợt dở để kết thúc.";
    render();
    return;
  }
  if (focusIsActive() || autoRunIsActive()) {
    status.daily =
      "Hãy dừng và đặt lại chuỗi Pomodoro trước khi kết thúc đợt dở.";
    render();
    return;
  }
  if (
    !window.confirm(
      `Kết thúc đợt đang dở? ` +
        `${run.completedSessions} phiên hoàn chỉnh vẫn được giữ; ` +
        `${run.remainingSessions} phiên chưa làm sẽ được bỏ khỏi mục tiêu.`,
    )
  ) {
    status.daily = "Đã giữ nguyên đợt hiện tại.";
    render();
    return;
  }
  const result = endIncompleteDailyFocusRun(
    dailyState,
    {
      timezone,
      runId: run.id,
      id: generateMutationId("end-run"),
      activeFocus: focusIsActive() || autoRunIsActive(),
    },
    now,
  );
  if (!result.changed) {
    const messages = {
      day_closed: "Ngày đã đóng nên không thể thay đổi đợt.",
      focus_active: "Hãy dừng chuỗi Pomodoro trước khi kết thúc đợt.",
      run_complete: "Đợt này đã hoàn tất, không cần kết thúc sớm.",
      run_already_ended: "Đợt này đã được kết thúc ở tab khác.",
      run_missing: "Không còn tìm thấy đợt này; dữ liệu có thể đã đổi ở tab khác.",
    };
    status.daily =
      messages[result.reason] ?? "Chưa thể kết thúc đợt này.";
    render();
    return;
  }
  const saved = persist(result.state);
  status.daily = saved.persisted
    ? `Đã kết thúc đợt dở: giữ ${run.completedSessions} phiên hoàn chỉnh, ` +
      `bỏ ${run.remainingSessions} phiên chưa làm. ` +
      "Bạn có thể chọn việc, mục tiêu và số phiên mới."
    : "Đợt chỉ kết thúc trong tab này vì không lưu được vào trình duyệt.";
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
      ? "Phiên đã được ghi trên máy. Chọn một kết quả để hoàn tất kiểm tra."
      : "Phiên có trong tab này nhưng chưa lưu được vào bộ nhớ trình duyệt.";
  refreshLocalDate();
  render();
}

function handlePomodoroEvent(event) {
  const completedMode = event?.transition?.completedMode;
  const completedPlannedBreak =
    event?.type === POMODORO_EVENTS.phaseCompleted &&
    (completedMode === POMODORO_MODES.shortBreak ||
      completedMode === POMODORO_MODES.longBreak) &&
    event?.previous?.autoRun?.awaitingBreak === true;
  if (completedPlannedBreak) {
    const result = completeDailyFocusRunBreak(
      dailyState,
      {
        planRunId: event.previous.autoRun.runId,
        breakPhaseId:
          event.previous.phaseId ?? event.transition?.phaseId,
        completedAt: event.occurredAt,
      },
      Date.now(),
    );
    if (result.changed) persist(result.state);
  }
  if (initialized) render();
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
        "Việc không còn được thực hiện; không thể yêu cầu hoàn thành.",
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
      autoRunIsActive()
        ? "Đã ghi nhận cần thêm một phiên; chuỗi đang tiếp tục theo mục tiêu đã chọn."
        : "Đã ghi nhận cần thêm một phiên; Pomodoro không tự khởi động.",
    [DAILY_FOCUS_OUTCOMES.completionRequested]:
      "Đã chuyển yêu cầu sang trò chuyện; việc chỉ đổi sau khi bạn duyệt.",
  };
  status.checkIn = saved.persisted
    ? messages[outcome] ?? "Đã lưu check-in."
    : "Bản kiểm tra chỉ còn trong tab này vì bộ nhớ trình duyệt không khả dụng.";
  status.daily = status.checkIn;
  render();
}

function closeDay() {
  refreshLocalDate();
  if (autoRunIsActive()) {
    status.close = "Hãy dừng chuỗi Pomodoro trước khi đóng ngày.";
    render();
    return;
  }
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
    activeFocus: focusIsActive() || autoRunIsActive(),
  });
  if (!result.changed) {
    const messages = {
      missing_plan: "Hãy lưu trọng tâm hôm nay trước khi đóng ngày.",
      already_closed: "Ngày hôm nay đã được đóng.",
      focus_active: "Hãy kết thúc hoặc đặt lại phần tập trung trước khi đóng ngày.",
      pending_check_ins: "Hãy xử lý check-in hôm nay trước khi đóng ngày.",
      invalid_close: "Hãy ghi một tiến triển cụ thể trước khi đóng ngày.",
    };
    status.close = messages[result.reason] ?? "Chưa thể đóng ngày.";
    render();
    return;
  }
  if (
    !window.confirm(
      "Đóng ngày hôm nay? Kế hoạch sẽ được khóa, nhưng không việc nào bị tự động thay đổi.",
    )
  ) {
    status.close = "Đã giữ ngày ở trạng thái mở.";
    render();
    return;
  }
  const saved = persist(result.state);
  status.close = saved.persisted
    ? "Đã đóng ngày. Không việc nào bị tự động hoàn thành, dời hoặc xóa."
    : "Ngày đã đóng trong tab này nhưng chưa lưu được vào bộ nhớ trình duyệt.";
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
  const compatibleKeys = new Set([
    DAILY_FOCUS_STORAGE_KEY,
    PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
    COMPAT_DAILY_FOCUS_STORAGE_KEY,
    LEGACY_DAILY_FOCUS_STORAGE_KEY,
  ]);
  if (!compatibleKeys.has(event.key)) return;
  if (event.key !== DAILY_FOCUS_STORAGE_KEY) {
    try {
      if (localStorage.getItem(DAILY_FOCUS_STORAGE_KEY) !== null) return;
    } catch (_) {
      // Continue through the storage adapter so unavailability is reported.
    }
  }
  const loaded = loadDailyFocusState();
  if (loaded.reason === "unsupported_version") {
    storageAvailable = false;
    status.daily =
      "Có kế hoạch từ bản mới hơn; bản này không ghi đè.";
    render();
    return;
  }
  const merged = mergeDailyFocusStates(dailyState, loaded.state);
  const repaired = saveDailyFocusState(merged);
  dailyState = repaired.state;
  storageAvailable = loaded.storageAvailable;
  if (!repaired.persisted) storageAvailable = false;
  status.daily = repaired.persisted
    ? "Đã đồng bộ kế hoạch từ tab dashboard khác."
    : "Đã nhận thay đổi nhưng chưa lưu được vào trình duyệt.";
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
  isAutoRunActive,
  isAutoRunAwaitingBreak,
}) {
  if (initialized) return false;
  initialized = true;
  if (typeof onStartFocus === "function") startFocus = onStartFocus;
  if (typeof onRequestTodoCompletion === "function") {
    requestTodoCompletion = onRequestTodoCompletion;
  }
  if (typeof isFocusSessionActive === "function") {
    focusSessionIsActive = isFocusSessionActive;
  }
  if (typeof isAutoRunActive === "function") {
    readAutoRunActive = isAutoRunActive;
  }
  if (typeof isAutoRunAwaitingBreak === "function") {
    readAutoRunAwaitingBreak = isAutoRunAwaitingBreak;
  }
  const loaded = loadDailyFocusState();
  dailyState = loaded.state;
  storageAvailable = loaded.storageAvailable;
  if (loaded.reason === "unsupported_version") {
    status.daily =
      "Có kế hoạch từ bản mới hơn; bản này không ghi đè.";
  } else if (!loaded.storageAvailable) {
    status.daily =
      "Không lưu được trong trình duyệt; dữ liệu chỉ còn ở tab này.";
  }
  unsubscribeFocusCompletion =
    subscribeFocusSessionCompletions(handleFocusCompletion);
  unsubscribePomodoro = subscribePomodoroEvents(handlePomodoroEvent);
  unbindView = bindDailyFocusView({
    onSavePlan: savePlan,
    onStartFocus: () => {
      void beginPlanFocus();
    },
    onEndCurrentRun: endCurrentRun,
    onPlanDraftChange: render,
    onCheckIn: (outcome) => {
      void checkIn(outcome);
    },
    onCloseDay: closeDay,
    onReportChange: changeReport,
  });
  window.addEventListener("storage", synchronizeFromStorage);
  window.addEventListener("pageshow", refreshDateIfNeeded);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  dateTimerId = window.setInterval(refreshDateIfNeeded, 60_000);
  render();
  return true;
}

function handleVisibilityChange() {
  if (!document.hidden) refreshDateIfNeeded();
}

export function destroyDailyFocus() {
  if (!initialized) return false;
  unsubscribeFocusCompletion?.();
  unsubscribePomodoro?.();
  unbindView?.();
  if (dateTimerId !== null) window.clearInterval?.(dateTimerId);
  window.removeEventListener?.("storage", synchronizeFromStorage);
  window.removeEventListener?.("pageshow", refreshDateIfNeeded);
  document.removeEventListener?.("visibilitychange", handleVisibilityChange);
  unsubscribeFocusCompletion = null;
  unsubscribePomodoro = null;
  unbindView = null;
  dateTimerId = null;
  startFocus = async () => ({ started: false, reason: "not_initialized" });
  requestTodoCompletion = async () => ({
    submitted: false,
    reason: "not_initialized",
  });
  focusSessionIsActive = () => false;
  readAutoRunActive = () => false;
  readAutoRunAwaitingBreak = () => false;
  initialized = false;
  return true;
}
