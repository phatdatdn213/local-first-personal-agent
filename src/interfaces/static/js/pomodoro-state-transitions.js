import {
  MAX_AUTO_RUN_FOCUS_SESSIONS,
  MAX_COMPLETED_FOCUS_SESSIONS,
  POMODORO_MODES,
  createPomodoroState,
  normalizePomodoroConfig,
  normalizePomodoroState,
  normalizedAutoRunId,
  normalizedPhaseIdentity,
  normalizedTodoId,
  parsePomodoroConfig,
  pomodoroLocalDateKey,
  pomodoroModeDurationSeconds,
} from "./pomodoro-state-normalization.js";
import {
  getPomodoroRemainingSeconds,
  isPomodoroStateForCurrentDay,
} from "./pomodoro-state-reporting.js";

export function startPomodoro(state, now = Date.now(), phaseId = null) {
  const normalized = normalizePomodoroState(state, now);
  if (normalized.running) return normalized;
  const remainingSeconds = getPomodoroRemainingSeconds(normalized, now);
  const duration = pomodoroModeDurationSeconds(
    normalized.mode,
    normalized.config,
  );
  const inferredStartedAt =
    now - Math.max(0, duration - remainingSeconds) * 1000;
  const requestedIdentity = normalizedPhaseIdentity(phaseId, now, now);
  return {
    ...normalized,
    running: true,
    remainingSeconds,
    endsAt: now + remainingSeconds * 1000,
    phaseId:
      normalized.phaseId ??
      requestedIdentity?.phaseId ??
      `phase-${String(now)}`,
    phaseStartedAt: normalized.phaseStartedAt ?? inferredStartedAt,
    autoRun:
      normalized.autoRun === null
        ? null
        : { ...normalized.autoRun, suspended: false },
  };
}
export function pausePomodoro(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: getPomodoroRemainingSeconds(normalized, now),
    endsAt: null,
    autoRun:
      normalized.autoRun === null
        ? null
        : { ...normalized.autoRun, suspended: true },
  };
}

export function resetPomodoroPhase(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: pomodoroModeDurationSeconds(
      normalized.mode,
      normalized.config,
    ),
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
    autoRun: null,
  };
}

function nextPomodoroMode(state, completedFocus) {
  if (state.mode !== POMODORO_MODES.focus) {
    return POMODORO_MODES.focus;
  }
  if (!completedFocus) return POMODORO_MODES.shortBreak;
  const completed = state.completedFocusSessions + 1;
  return completed % state.config.longBreakEvery === 0
    ? POMODORO_MODES.longBreak
    : POMODORO_MODES.shortBreak;
}

function transitionPomodoroPhase(
  state,
  completedFocus,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  const completedMode = normalized.mode;
  const nextMode = nextPomodoroMode(normalized, completedFocus);
  const completedFocusSessions =
    completedMode === POMODORO_MODES.focus && completedFocus
      ? normalized.completedFocusSessions + 1
      : normalized.completedFocusSessions;
  const reachedAutoRunTarget =
    completedMode !== POMODORO_MODES.focus &&
    normalized.autoRun?.awaitingBreak === true &&
    normalized.completedFocusSessions >=
      normalized.autoRun.stopAfterFocusCount;
  let autoRun = normalized.autoRun;
  if (reachedAutoRunTarget) {
    autoRun = null;
  } else if (
    completedMode === POMODORO_MODES.focus &&
    completedFocus &&
    autoRun !== null
  ) {
    autoRun = { ...autoRun, awaitingBreak: true };
  } else if (
    completedMode !== POMODORO_MODES.focus &&
    autoRun?.awaitingBreak === true
  ) {
    autoRun = { ...autoRun, awaitingBreak: false };
  }
  return {
    completedMode,
    nextMode,
    reachedAutoRunTarget,
    state: {
      ...normalized,
      mode: nextMode,
      running: false,
      remainingSeconds: pomodoroModeDurationSeconds(
        nextMode,
        normalized.config,
      ),
      endsAt: null,
      phaseId: null,
      phaseStartedAt: null,
      completedFocusSessions,
      autoRun,
    },
  };
}

export function completePomodoroPhase(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return transitionPomodoroPhase(
    normalized,
    normalized.mode === POMODORO_MODES.focus,
    now,
  );
}

export function skipPomodoroPhase(state, now = Date.now()) {
  const transition = transitionPomodoroPhase(state, false, now);
  return {
    ...transition,
    state: { ...transition.state, autoRun: null },
  };
}

export function applyPomodoroConfig(
  state,
  config,
  now = Date.now(),
) {
  const parsedConfig = parsePomodoroConfig(config);
  if (parsedConfig === null) return null;
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: pomodoroModeDurationSeconds(
      normalized.mode,
      parsedConfig,
    ),
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
    autoRun: null,
    config: parsedConfig,
  };
}

export function ensurePomodoroPhaseIdentity(
  state,
  phaseId,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  if (normalized.phaseId !== null || !normalized.running) return normalized;
  const identity = normalizedPhaseIdentity(phaseId, now, now);
  if (identity === null) return normalized;
  const duration = pomodoroModeDurationSeconds(
    normalized.mode,
    normalized.config,
  );
  const inferredStart = Number(normalized.endsAt) - duration * 1000;
  return {
    ...normalized,
    phaseId: identity.phaseId,
    phaseStartedAt:
      Number.isSafeInteger(inferredStart) && inferredStart > 0
        ? inferredStart
        : now,
  };
}

export function armPomodoroAutoRun(state, details, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  const runId = normalizedAutoRunId(details?.runId);
  const todoId = normalizedTodoId(details?.todoId);
  const focusSessions = details?.focusSessions;
  const stopAfterFocusCount =
    normalized.completedFocusSessions + focusSessions;
  if (
    runId === null ||
    todoId === null ||
    !isPomodoroStateForCurrentDay(normalized, now) ||
    !Number.isSafeInteger(focusSessions) ||
    focusSessions < 1 ||
    focusSessions > MAX_AUTO_RUN_FOCUS_SESSIONS ||
    stopAfterFocusCount > MAX_COMPLETED_FOCUS_SESSIONS
  ) {
    return null;
  }
  return {
    ...normalized,
    autoRun: {
      runId,
      todoId,
      cycleDate: normalized.cycleDate,
      stopAfterFocusCount,
      awaitingBreak: false,
      suspended: false,
    },
  };
}

export function cancelPomodoroAutoRun(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return normalized.autoRun === null
    ? normalized
    : { ...normalized, autoRun: null };
}

export function requestPomodoroAutoRunStopAfterCurrentSession(
  state,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  if (normalized.autoRun === null) return null;
  const finishingBreak = normalized.autoRun.awaitingBreak === true;
  const finishingFocus =
    normalized.mode === POMODORO_MODES.focus && normalized.running;
  if (!finishingBreak && !finishingFocus) return null;
  return {
    ...normalized,
    autoRun: {
      ...normalized.autoRun,
      stopAfterFocusCount:
        normalized.completedFocusSessions + (finishingFocus ? 1 : 0),
    },
  };
}

export function resetPomodoroCycle(state, now = Date.now()) {
  return createPomodoroState(
    normalizePomodoroConfig(state?.config),
    now,
  );
}
