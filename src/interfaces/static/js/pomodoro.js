import {
  COMPAT_POMODORO_STORAGE_KEY,
  LEGACY_POMODORO_STORAGE_KEY,
  PREVIOUS_POMODORO_STORAGE_KEY,
  POMODORO_MODES,
  POMODORO_STORAGE_KEY,
  applyPomodoroConfig,
  armPomodoroAutoRun,
  cancelPomodoroAutoRun,
  completePomodoroPhase,
  deterministicPomodoroPhaseId,
  ensurePomodoroPhaseIdentity,
  getPomodoroRemainingSeconds,
  isPomodoroAutoRunActive as hasPomodoroAutoRun,
  isPomodoroAutoRunAwaitingBreak as hasPomodoroAutoRunAwaitingBreak,
  isPomodoroStateForCurrentDay,
  pausePomodoro,
  pomodoroAutoRunRemainingFocusSessions,
  pomodoroModeDurationSeconds,
  resetPomodoroCycle,
  requestPomodoroAutoRunStopAfterCurrentSession,
  shouldContinuePomodoroAutoRun,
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
import { createPomodoroView } from "./pomodoro-view.js";

const MODE_LABELS = Object.freeze({
  [POMODORO_MODES.focus]: "Tập trung",
  [POMODORO_MODES.shortBreak]: "Nghỉ ngắn",
  [POMODORO_MODES.longBreak]: "Nghỉ dài",
});

let pomodoroState = loadPomodoroState();
let storageAvailable = true;
let timerId = null;
let initialized = false;
let pomodoroView = null;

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
  pomodoroView?.setStatus(message, { storageAvailable });
}

function persistPomodoroState() {
  storageAvailable = savePomodoroState(pomodoroState);
  return storageAvailable;
}

function pomodoroSnapshot(now = Date.now()) {
  const autoRun = pomodoroState.autoRun;
  return Object.freeze({
    mode: pomodoroState.mode,
    running: pomodoroState.running,
    remainingSeconds: getPomodoroRemainingSeconds(pomodoroState, now),
    endsAt: pomodoroState.endsAt,
    phaseId: pomodoroState.phaseId,
    phaseStartedAt: pomodoroState.phaseStartedAt,
    completedFocusSessions: pomodoroState.completedFocusSessions,
    cycleDate: pomodoroState.cycleDate,
    autoRun:
      autoRun === null
        ? null
        : Object.freeze({
            runId: autoRun.runId,
            todoId: autoRun.todoId,
            cycleDate: autoRun.cycleDate,
            awaitingBreak: autoRun.awaitingBreak,
            suspended: autoRun.suspended,
            remainingFocusSessions:
              pomodoroAutoRunRemainingFocusSessions(pomodoroState, now),
          }),
    config: Object.freeze({ ...pomodoroState.config }),
  });
}

export function getPomodoroSnapshot(now = Date.now()) {
  return pomodoroSnapshot(now);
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

function renderPomodoro(now = Date.now()) {
  const remaining = getPomodoroRemainingSeconds(pomodoroState, now);
  const duration = pomodoroModeDurationSeconds(
    pomodoroState.mode,
    pomodoroState.config,
  );
  const autoRunActive = hasPomodoroAutoRun(pomodoroState, now);
  const remainingAutoRunFocusSessions = autoRunActive
    ? pomodoroAutoRunRemainingFocusSessions(pomodoroState, now)
    : 0;
  const primaryActionLabel = pomodoroState.running
    ? "Tạm dừng"
    : autoRunActive
      ? "Tiếp tục chuỗi"
      : pomodoroState.phaseId !== null
        ? "Tiếp tục"
        : "Bắt đầu";
  const autoRunSummary = autoRunActive
    ? remainingAutoRunFocusSessions > 0
      ? ` · chuỗi còn ${remainingAutoRunFocusSessions} phiên`
      : " · đang nghỉ để hoàn tất phiên cuối"
    : "";
  pomodoroView?.render({
    config: pomodoroState.config,
    cycleSummary:
      `Hôm nay đã hoàn thành ${pomodoroState.completedFocusSessions} lượt tập trung · ` +
      `nghỉ dài mỗi ${pomodoroState.config.longBreakEvery} lượt` +
      autoRunSummary,
    durationSeconds: duration,
    formattedRemaining: formatRemaining(remaining),
    modeLabel: modeLabel(pomodoroState.mode),
    primaryActionLabel,
    remainingSeconds: remaining,
    running: pomodoroState.running,
    settingsDisabled: pomodoroState.running || autoRunActive,
  });
}

function finishPomodoroPhase(
  now = Date.now(),
  cause = "timer",
  { allowAutoContinue = true } = {},
) {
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
  pomodoroState = allowAutoContinue
    ? transition.state
    : cancelPomodoroAutoRun(transition.state, now);
  const autoContinues =
    allowAutoContinue &&
    shouldContinuePomodoroAutoRun(pomodoroState, now);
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
      autoContinues,
      reachedAutoRunTarget: transition.reachedAutoRunTarget === true,
    }),
  });
  setPomodoroStatus(
    `Đã hoàn thành ${modeLabel(transition.completedMode)}. ` +
      (autoContinues
        ? `Đang tự động bắt đầu ${modeLabel(transition.nextMode)}.`
        : transition.reachedAutoRunTarget
          ? "Đã hoàn tất đủ số phiên, gồm cả thời gian nghỉ."
          : `${modeLabel(transition.nextMode)} đã sẵn sàng; bấm “Bắt đầu” khi muốn tiếp tục.`),
  );
  renderPomodoro();
  return Object.freeze({
    ...transition,
    autoContinues,
  });
}

function reconcileExpiredPomodoro(
  now = Date.now(),
  cause = "timer",
  options = {},
) {
  if (
    pomodoroState.running &&
    getPomodoroRemainingSeconds(pomodoroState, now) <= 0
  ) {
    return finishPomodoroPhase(now, cause, options);
  }
  return null;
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
  const completion = reconcileExpiredPomodoro(now, cause);
  const dayChanged = reconcilePomodoroDay(now);
  let autoStarted = false;
  if (
    !dayChanged &&
    !pomodoroState.running &&
    shouldContinuePomodoroAutoRun(pomodoroState, now)
  ) {
    autoStarted = startReadyPomodoroPhase({
      now,
      cause: "automation",
      phaseId: deterministicPomodoroPhaseId(
        pomodoroState,
        pomodoroState.mode,
        now,
      ),
    });
  }
  return {
    autoStarted,
    completion,
    dayChanged,
    expired: completion !== null,
  };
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
  const reconciliation = reconcilePomodoroLifecycle(now, "timer");
  if (reconciliation.expired || reconciliation.autoStarted) return;
  const wasRunning = pomodoroState.running;
  if (wasRunning) {
    const previous = pomodoroSnapshot(now);
    pomodoroState = pausePomodoro(pomodoroState, now);
    const persisted = persistPomodoroState();
    publishLifecycleEvent({
      type: POMODORO_EVENTS.phasePaused,
      cause: "user",
      occurredAt: now,
      persisted,
      previous,
    });
    setPomodoroStatus(
      hasPomodoroAutoRun(pomodoroState, now)
        ? "Đã tạm dừng chuỗi. Bấm “Tiếp tục chuỗi” để chạy tiếp."
        : "Đã tạm dừng phiên hiện tại.",
    );
    renderPomodoro(now);
    return;
  }
  startReadyPomodoroPhase({
    now,
    cause: "user",
    phaseId:
      deterministicPomodoroPhaseId(
        pomodoroState,
        pomodoroState.mode,
        now,
      ) ?? generatePomodoroPhaseId(),
  });
}

function startReadyPomodoroPhase({
  now = Date.now(),
  cause = "user",
  phaseId = null,
} = {}) {
  if (pomodoroState.running) return false;
  const previous = pomodoroSnapshot(now);
  pomodoroState = startPomodoro(
    pomodoroState,
    now,
    phaseId ?? generatePomodoroPhaseId(),
  );
  if (!pomodoroState.running) return false;
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.phaseStarted,
    cause,
    occurredAt: now,
    persisted,
    previous,
    transition: Object.freeze({
      phaseId: pomodoroState.phaseId,
      phaseStartedAt: pomodoroState.phaseStartedAt,
      plannedSeconds: pomodoroModeDurationSeconds(
        pomodoroState.mode,
        pomodoroState.config,
      ),
      autoRun: hasPomodoroAutoRun(pomodoroState, now),
    }),
  });
  setPomodoroStatus(
    cause === "automation"
      ? `${modeLabel(pomodoroState.mode)} đã tự động bắt đầu.`
      : hasPomodoroAutoRun(pomodoroState, now)
        ? `Chuỗi đã bắt đầu: ${modeLabel(pomodoroState.mode)} đang chạy.`
        : `${modeLabel(pomodoroState.mode)} đang chạy.`,
  );
  renderPomodoro(now);
  return true;
}

function stopPomodoroCycle(
  message = "Đã dừng Pomodoro và đặt lại chu kỳ hôm nay.",
) {
  const now = Date.now();
  reconcileExpiredPomodoro(now, "timer", { allowAutoContinue: false });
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
  const reconciliation = reconcilePomodoroLifecycle(now, "timer");
  if (reconciliation.expired || reconciliation.autoStarted) return;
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
      `${modeLabel(transition.nextMode)} đã sẵn sàng.` +
      (previous.autoRun !== null
        ? " Chuỗi tự động đã dừng."
        : ""),
  );
  renderPomodoro();
}

function resetCurrentPomodoroCycle() {
  stopPomodoroCycle("Đã đặt lại chu kỳ Pomodoro hôm nay.");
}

function applyPomodoroSettings() {
  const now = Date.now();
  const reconciliation = reconcilePomodoroLifecycle(now, "timer");
  if (reconciliation.expired || reconciliation.autoStarted) return;
  if (pomodoroState.running) {
    setPomodoroStatus("Hãy tạm dừng trước khi đổi cấu hình.");
    return;
  }
  const previous = pomodoroSnapshot(now);
  const updated = applyPomodoroConfig(
    pomodoroState,
    pomodoroView.readConfig(),
    now,
  );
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
    event.key !== PREVIOUS_POMODORO_STORAGE_KEY &&
    event.key !== COMPAT_POMODORO_STORAGE_KEY &&
    event.key !== LEGACY_POMODORO_STORAGE_KEY
  ) {
    return;
  }
  const now = Date.now();
  const previous = pomodoroSnapshot(now);
  pomodoroState = loadPomodoroState();
  storageAvailable = true;
  const reconciliation = reconcilePomodoroLifecycle(now, "storage");
  if (
    !reconciliation.expired &&
    !reconciliation.dayChanged &&
    !reconciliation.autoStarted
  ) {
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
  if (timerId !== null) return false;
  initialized = true;
  pomodoroState = loadPomodoroState();
  pomodoroView = createPomodoroView();
  const now = Date.now();
  const reconciliation = reconcilePomodoroLifecycle(now, "reload");
  pomodoroState = ensurePomodoroPhaseIdentity(
    pomodoroState,
    generatePomodoroPhaseId(),
    now,
  );
  const persisted = persistPomodoroState();
  if (
    !reconciliation.expired &&
    !reconciliation.dayChanged &&
    !reconciliation.autoStarted
  ) {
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
        : hasPomodoroAutoRun(pomodoroState, now)
          ? "Chuỗi đang tạm dừng. Bấm “Tiếp tục chuỗi” để chạy tiếp."
          : "Sẵn sàng. Phiên kế tiếp chỉ chạy khi bạn bấm “Bắt đầu”.",
    );
    renderPomodoro();
  }

  pomodoroView.bind({
    onApplySettings: applyPomodoroSettings,
    onResetCycle: resetCurrentPomodoroCycle,
    onSkip: skipCurrentPomodoroPhase,
    onStop: () => stopPomodoroCycle(),
    onToggle: togglePomodoro,
  });
  document.addEventListener("visibilitychange", handleVisibilityChange);
  window.addEventListener("pageshow", tickPomodoro);
  window.addEventListener("storage", synchronizePomodoroFromStorage);
  timerId = window.setInterval(tickPomodoro, 1000);
  return true;
}

function handleVisibilityChange() {
  if (!document.hidden) tickPomodoro();
}

export function destroyPomodoro() {
  if (!initialized) return false;
  if (timerId !== null) window.clearInterval?.(timerId);
  document.removeEventListener?.("visibilitychange", handleVisibilityChange);
  window.removeEventListener?.("pageshow", tickPomodoro);
  window.removeEventListener?.("storage", synchronizePomodoroFromStorage);
  pomodoroView?.destroy();
  pomodoroView = null;
  timerId = null;
  initialized = false;
  return true;
}

export function startFocusPomodoro({
  autoRunFocusSessions = null,
  autoRunTodoId = null,
  autoRunId = null,
} = {}) {
  if (!initialized) return { started: false, reason: "not_initialized" };
  const now = Date.now();
  const reconciliation = reconcilePomodoroLifecycle(now, "timer");
  if (reconciliation.expired || reconciliation.autoStarted) {
    return { started: false, reason: "phase_completed" };
  }
  if (hasPomodoroAutoRun(pomodoroState, now)) {
    return { started: false, reason: "auto_run_active" };
  }
  const wantsAutoRun = autoRunFocusSessions !== null;
  if (
    pomodoroState.running &&
    (!wantsAutoRun || pomodoroState.mode === POMODORO_MODES.focus)
  ) {
    return {
      started: false,
      reason:
        pomodoroState.mode === POMODORO_MODES.focus
          ? "focus_running"
          : "break_running",
    };
  }
  if (!wantsAutoRun && pomodoroState.mode !== POMODORO_MODES.focus) {
    return { started: false, reason: "break_ready" };
  }
  if (wantsAutoRun) {
    const previous = pomodoroSnapshot(now);
    const armed = armPomodoroAutoRun(
      pomodoroState,
      {
        runId: autoRunId,
        todoId: autoRunTodoId,
        focusSessions: autoRunFocusSessions,
      },
      now,
    );
    if (armed === null) {
      return { started: false, reason: "invalid_auto_run" };
    }
    pomodoroState = armed;
    if (
      pomodoroState.running &&
      pomodoroState.mode !== POMODORO_MODES.focus
    ) {
      const persisted = persistPomodoroState();
      publishLifecycleEvent({
        type: POMODORO_EVENTS.automationArmed,
        cause: "user",
        occurredAt: now,
        persisted,
        previous,
        transition: Object.freeze({
          remainingFocusSessions:
            pomodoroAutoRunRemainingFocusSessions(pomodoroState, now),
        }),
      });
      setPomodoroStatus(
        `${modeLabel(pomodoroState.mode)} đang chạy; chuỗi Pomodoro sẽ tự tiếp tục sau giờ nghỉ.`,
      );
      renderPomodoro(now);
      return { started: true, reason: "started" };
    }
  }
  const started = startReadyPomodoroPhase({
    now,
    cause: "user",
    phaseId:
      deterministicPomodoroPhaseId(
        pomodoroState,
        pomodoroState.mode,
        now,
      ) ?? generatePomodoroPhaseId(),
  });
  if (!started && wantsAutoRun) {
    pomodoroState = cancelPomodoroAutoRun(pomodoroState, now);
    persistPomodoroState();
  }
  return {
    started,
    reason: started ? "started" : "not_started",
  };
}

export function isPomodoroAutoRunActive() {
  return hasPomodoroAutoRun(pomodoroState, Date.now());
}

export function isPomodoroAutoRunAwaitingBreak() {
  return hasPomodoroAutoRunAwaitingBreak(pomodoroState, Date.now());
}

export function cancelPomodoroAutoRunForTodo(todoId) {
  const normalizedTodoId = Number(todoId);
  if (
    !hasPomodoroAutoRun(pomodoroState, Date.now()) ||
    pomodoroState.autoRun?.todoId !== normalizedTodoId
  ) {
    return false;
  }
  const now = Date.now();
  const previous = pomodoroSnapshot(now);
  const gracefulStop = requestPomodoroAutoRunStopAfterCurrentSession(
    pomodoroState,
    now,
  );
  if (gracefulStop !== null) {
    pomodoroState = gracefulStop;
    persistPomodoroState();
    setPomodoroStatus(
      pomodoroState.autoRun?.awaitingBreak
        ? "Todo mục tiêu không còn hoạt động; chuỗi sẽ dừng sau giờ nghỉ hiện tại."
        : "Todo mục tiêu không còn hoạt động; chuỗi sẽ hoàn tất phiên hiện tại rồi dừng.",
    );
    renderPomodoro(now);
    return true;
  }
  pomodoroState = cancelPomodoroAutoRun(pomodoroState, now);
  const persisted = persistPomodoroState();
  publishLifecycleEvent({
    type: POMODORO_EVENTS.automationCancelled,
    cause: "automation",
    occurredAt: now,
    persisted,
    previous,
    transition: Object.freeze({ reason: "todo_unavailable" }),
  });
  setPomodoroStatus(
    "Đã dừng chuỗi tự động vì Todo mục tiêu không còn hoạt động.",
  );
  renderPomodoro(now);
  return true;
}
