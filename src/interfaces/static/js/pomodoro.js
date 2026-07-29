import {
  LEGACY_POMODORO_STORAGE_KEY,
  POMODORO_MODES,
  POMODORO_STORAGE_KEY,
  applyPomodoroConfig,
  completePomodoroPhase,
  ensurePomodoroPhaseIdentity,
  getPomodoroRemainingSeconds,
  isPomodoroStateForCurrentDay,
  pausePomodoro,
  pomodoroModeDurationSeconds,
  resetPomodoroCycle,
  skipPomodoroPhase,
  startPomodoro,
} from "./pomodoro-state.js";
import {
  loadPomodoroState,
  savePomodoroState,
} from "./pomodoro-storage.js";
import {
  POMODORO_EVENTS,
  publishPomodoroEvent,
} from "./pomodoro-events.js";
import { element } from "./ui.js";

const MODE_LABELS = Object.freeze({
  [POMODORO_MODES.focus]: "Tập trung",
  [POMODORO_MODES.shortBreak]: "Nghỉ ngắn",
  [POMODORO_MODES.longBreak]: "Nghỉ dài",
});

let pomodoroState = loadPomodoroState();
let storageAvailable = true;
let timerId = null;
let initialized = false;

function generatePomodoroPhaseId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return (
    `phase-${Date.now().toString(36)}-` +
    Math.random().toString(36).slice(2, 12)
  );
}

function modeLabel(mode) {
  return MODE_LABELS[mode] || MODE_LABELS[POMODORO_MODES.focus];
}

function formatRemaining(seconds) {
  const bounded = Math.max(0, Math.ceil(seconds));
  const minutes = Math.floor(bounded / 60);
  const remainder = bounded % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function setPomodoroStatus(message) {
  element("pomodoroStatus").textContent = storageAvailable
    ? message
    : `${message} Bộ nhớ trình duyệt không khả dụng; trạng thái chỉ còn trong tab này.`;
}

function persistPomodoroState() {
  storageAvailable = savePomodoroState(pomodoroState);
  return storageAvailable;
}

function pomodoroSnapshot(now = Date.now()) {
  return Object.freeze({
    mode: pomodoroState.mode,
    running: pomodoroState.running,
    remainingSeconds: getPomodoroRemainingSeconds(pomodoroState, now),
    endsAt: pomodoroState.endsAt,
    phaseId: pomodoroState.phaseId,
    phaseStartedAt: pomodoroState.phaseStartedAt,
    completedFocusSessions: pomodoroState.completedFocusSessions,
    cycleDate: pomodoroState.cycleDate,
    config: Object.freeze({ ...pomodoroState.config }),
  });
}

function publishLifecycleEvent({
  type,
  cause,
  occurredAt,
  persisted,
  previous = null,
  transition = null,
}) {
  publishPomodoroEvent({
    type,
    cause,
    occurredAt,
    persisted,
    previous,
    current: pomodoroSnapshot(occurredAt),
    transition,
  });
}

function setSettingsDisabled(disabled) {
  for (const id of [
    "pomodoroFocusMinutes",
    "pomodoroShortBreakMinutes",
    "pomodoroLongBreakMinutes",
    "pomodoroLongBreakEvery",
    "pomodoroApplySettingsButton",
  ]) {
    element(id).disabled = disabled;
  }
}

function renderPomodoro(now = Date.now()) {
  const remaining = getPomodoroRemainingSeconds(pomodoroState, now);
  const duration = pomodoroModeDurationSeconds(
    pomodoroState.mode,
    pomodoroState.config,
  );
  element("pomodoroModeLabel").textContent = modeLabel(pomodoroState.mode);
  element("pomodoroTimer").textContent = formatRemaining(remaining);
  element("pomodoroTimer").dateTime = `PT${remaining}S`;
  element("pomodoroProgress").max = duration;
  element("pomodoroProgress").value = Math.max(0, duration - remaining);
  element("pomodoroStartPauseButton").textContent = pomodoroState.running
    ? "Tạm dừng"
    : "Bắt đầu";
  element("pomodoroCycleCount").textContent =
    `Hôm nay đã hoàn thành ${pomodoroState.completedFocusSessions} phiên tập trung · ` +
    `nghỉ dài mỗi ${pomodoroState.config.longBreakEvery} phiên`;

  element("pomodoroFocusMinutes").value =
    pomodoroState.config.focusMinutes;
  element("pomodoroShortBreakMinutes").value =
    pomodoroState.config.shortBreakMinutes;
  element("pomodoroLongBreakMinutes").value =
    pomodoroState.config.longBreakMinutes;
  element("pomodoroLongBreakEvery").value =
    pomodoroState.config.longBreakEvery;
  setSettingsDisabled(pomodoroState.running);
}

function finishPomodoroPhase(now = Date.now(), cause = "timer") {
  const previous = pomodoroSnapshot(now);
  const plannedSeconds = pomodoroModeDurationSeconds(
    pomodoroState.mode,
    pomodoroState.config,
  );
  const deadline = Number(pomodoroState.endsAt);
  const completedAt =
    Number.isSafeInteger(deadline) && deadline > 0 && deadline <= now
      ? deadline
      : now;
  const transition = completePomodoroPhase(pomodoroState, now);
  pomodoroState = transition.state;
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.phaseCompleted,
    cause,
    occurredAt: completedAt,
    persisted,
    previous,
    transition: Object.freeze({
      completedMode: transition.completedMode,
      nextMode: transition.nextMode,
      phaseId: previous.phaseId,
      phaseStartedAt: previous.phaseStartedAt,
      plannedSeconds,
    }),
  });
  setPomodoroStatus(
    `Đã hoàn thành ${modeLabel(transition.completedMode)}. ` +
      `${modeLabel(transition.nextMode)} đã sẵn sàng; bấm “Bắt đầu” khi muốn tiếp tục.`,
  );
  renderPomodoro();
}

function reconcileExpiredPomodoro(now = Date.now(), cause = "timer") {
  if (
    pomodoroState.running &&
    getPomodoroRemainingSeconds(pomodoroState, now) <= 0
  ) {
    finishPomodoroPhase(now, cause);
    return true;
  }
  return false;
}

function reconcilePomodoroDay(now = Date.now()) {
  if (isPomodoroStateForCurrentDay(pomodoroState, now)) return false;
  const previous = pomodoroSnapshot(now);
  pomodoroState = resetPomodoroCycle(pomodoroState, now);
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.cycleReset,
    cause: "day_boundary",
    occurredAt: now,
    persisted,
    previous,
  });
  setPomodoroStatus(
    "Đã bắt đầu chu kỳ Pomodoro mới cho hôm nay; số phiên được tính lại từ 0.",
  );
  renderPomodoro(now);
  return true;
}

function reconcilePomodoroLifecycle(now = Date.now(), cause = "timer") {
  const expired = reconcileExpiredPomodoro(now, cause);
  const dayChanged = reconcilePomodoroDay(now);
  return { dayChanged, expired };
}

function tickPomodoro() {
  const now = Date.now();
  const reconciliation = reconcilePomodoroLifecycle(now, "timer");
  if (
    !reconciliation.expired &&
    !reconciliation.dayChanged &&
    pomodoroState.running
  ) {
    renderPomodoro(now);
  }
}

function togglePomodoro() {
  const now = Date.now();
  if (reconcilePomodoroLifecycle(now, "timer").expired) return;
  const previous = pomodoroSnapshot(now);
  const wasRunning = pomodoroState.running;
  if (wasRunning) {
    pomodoroState = pausePomodoro(pomodoroState, now);
  } else {
    pomodoroState = startPomodoro(
      pomodoroState,
      now,
      generatePomodoroPhaseId(),
    );
  }
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: wasRunning
      ? POMODORO_EVENTS.phasePaused
      : POMODORO_EVENTS.phaseStarted,
    cause: "user",
    occurredAt: now,
    persisted,
    previous,
    transition: wasRunning
      ? null
      : Object.freeze({
          phaseId: pomodoroState.phaseId,
          phaseStartedAt: pomodoroState.phaseStartedAt,
          plannedSeconds: pomodoroModeDurationSeconds(
            pomodoroState.mode,
            pomodoroState.config,
          ),
        }),
  });
  setPomodoroStatus(
    pomodoroState.running
      ? `${modeLabel(pomodoroState.mode)} đang chạy.`
      : "Đã tạm dừng phiên hiện tại.",
  );
  renderPomodoro(now);
}

function stopPomodoroCycle(
  message = "Đã dừng Pomodoro và đặt lại chu kỳ hôm nay.",
) {
  const now = Date.now();
  reconcileExpiredPomodoro(now, "timer");
  if (reconcilePomodoroDay(now)) {
    setPomodoroStatus(message);
    return;
  }
  const previous = pomodoroSnapshot(now);
  pomodoroState = resetPomodoroCycle(pomodoroState, now);
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.cycleReset,
    cause: "user",
    occurredAt: now,
    persisted,
    previous,
  });
  setPomodoroStatus(message);
  renderPomodoro(now);
}

function skipCurrentPomodoroPhase() {
  const now = Date.now();
  if (reconcilePomodoroLifecycle(now, "timer").expired) return;
  const previous = pomodoroSnapshot(now);
  const transition = skipPomodoroPhase(pomodoroState, now);
  pomodoroState = transition.state;
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.phaseSkipped,
    cause: "user",
    occurredAt: now,
    persisted,
    previous,
    transition: Object.freeze({
      completedMode: transition.completedMode,
      nextMode: transition.nextMode,
      phaseId: previous.phaseId,
    }),
  });
  setPomodoroStatus(
    `Đã bỏ qua ${modeLabel(transition.completedMode)}. ` +
      `${modeLabel(transition.nextMode)} đã sẵn sàng.`,
  );
  renderPomodoro();
}

function resetCurrentPomodoroCycle() {
  stopPomodoroCycle("Đã đặt lại chu kỳ Pomodoro hôm nay.");
}

function applyPomodoroSettings() {
  const now = Date.now();
  if (reconcilePomodoroLifecycle(now, "timer").expired) return;
  if (pomodoroState.running) {
    setPomodoroStatus("Hãy tạm dừng trước khi đổi cấu hình.");
    return;
  }
  const previous = pomodoroSnapshot(now);
  const updated = applyPomodoroConfig(pomodoroState, {
    focusMinutes: element("pomodoroFocusMinutes").value,
    shortBreakMinutes: element("pomodoroShortBreakMinutes").value,
    longBreakMinutes: element("pomodoroLongBreakMinutes").value,
    longBreakEvery: element("pomodoroLongBreakEvery").value,
  }, now);
  if (updated === null) {
    setPomodoroStatus("Cấu hình không hợp lệ; hãy kiểm tra lại các giới hạn.");
    return;
  }
  pomodoroState = updated;
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.configApplied,
    cause: "user",
    occurredAt: now,
    persisted,
    previous,
    transition: Object.freeze({
      plannedSeconds: pomodoroModeDurationSeconds(
        pomodoroState.mode,
        pomodoroState.config,
      ),
    }),
  });
  setPomodoroStatus("Đã lưu cấu hình và đặt lại thời gian của phiên hiện tại.");
  renderPomodoro();
}

function synchronizePomodoroFromStorage(event) {
  if (
    event.key !== POMODORO_STORAGE_KEY &&
    event.key !== LEGACY_POMODORO_STORAGE_KEY
  ) {
    return;
  }
  const now = Date.now();
  const previous = pomodoroSnapshot(now);
  pomodoroState = loadPomodoroState();
  storageAvailable = true;
  const reconciliation = reconcilePomodoroLifecycle(now, "storage");
  if (!reconciliation.expired && !reconciliation.dayChanged) {
    publishLifecycleEvent({
      type: POMODORO_EVENTS.storageSynced,
      cause: "storage",
      occurredAt: now,
      persisted: true,
      previous,
    });
    setPomodoroStatus("Đã đồng bộ Pomodoro từ tab dashboard khác.");
    renderPomodoro();
  }
}

export function initializePomodoro() {
  if (timerId !== null) return;
  initialized = true;
  const now = Date.now();
  const reconciliation = reconcilePomodoroLifecycle(now, "reload");
  pomodoroState = ensurePomodoroPhaseIdentity(
    pomodoroState,
    generatePomodoroPhaseId(),
    now,
  );
  const persisted = persistPomodoroState();
  if (!reconciliation.expired && !reconciliation.dayChanged) {
    publishLifecycleEvent({
      type: POMODORO_EVENTS.initialized,
      cause: "reload",
      occurredAt: now,
      persisted,
      transition: Object.freeze({
        plannedSeconds: pomodoroModeDurationSeconds(
          pomodoroState.mode,
          pomodoroState.config,
        ),
        phaseId: pomodoroState.phaseId,
        phaseStartedAt: pomodoroState.phaseStartedAt,
      }),
    });
    setPomodoroStatus(
      pomodoroState.running
        ? `${modeLabel(pomodoroState.mode)} đang tiếp tục.`
        : "Sẵn sàng. Phiên kế tiếp chỉ chạy khi bạn bấm “Bắt đầu”.",
    );
    renderPomodoro();
  }

  element("pomodoroStartPauseButton").addEventListener(
    "click",
    togglePomodoro,
  );
  element("pomodoroResetButton").addEventListener(
    "click",
    () => stopPomodoroCycle(),
  );
  element("pomodoroSkipButton").addEventListener(
    "click",
    skipCurrentPomodoroPhase,
  );
  element("pomodoroResetCycleButton").addEventListener(
    "click",
    resetCurrentPomodoroCycle,
  );
  element("pomodoroApplySettingsButton").addEventListener(
    "click",
    applyPomodoroSettings,
  );
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) tickPomodoro();
  });
  window.addEventListener("pageshow", tickPomodoro);
  window.addEventListener("storage", synchronizePomodoroFromStorage);
  timerId = window.setInterval(tickPomodoro, 1000);
}

export function startFocusPomodoro() {
  if (!initialized) return { started: false, reason: "not_initialized" };
  const reconciliation = reconcilePomodoroLifecycle(Date.now(), "timer");
  if (reconciliation.expired) {
    return { started: false, reason: "phase_completed" };
  }
  if (pomodoroState.running) {
    return {
      started: false,
      reason:
        pomodoroState.mode === POMODORO_MODES.focus
          ? "focus_running"
          : "break_running",
    };
  }
  if (pomodoroState.mode !== POMODORO_MODES.focus) {
    return { started: false, reason: "break_ready" };
  }
  togglePomodoro();
  return {
    started: pomodoroState.running,
    reason: pomodoroState.running ? "started" : "not_started",
  };
}
