import {
  POMODORO_MODES,
  POMODORO_STATE_VERSION,
  boundedRemainingSeconds,
  normalizePomodoroState,
  pomodoroLocalDateKey,
  pomodoroModeDurationSeconds,
} from "./pomodoro-state-normalization.js";

export function isPomodoroStateForCurrentDay(
  state,
  now = Date.now(),
) {
  return (
    state?.version === POMODORO_STATE_VERSION &&
    state?.cycleDate === pomodoroLocalDateKey(now)
  );
}
export function getPomodoroRemainingSeconds(state, now = Date.now()) {
  const duration = pomodoroModeDurationSeconds(state.mode, state.config);
  if (state.running && Number.isFinite(state.endsAt)) {
    return Math.min(
      duration,
      Math.max(0, Math.ceil((state.endsAt - now) / 1000)),
    );
  }
  return boundedRemainingSeconds(state.remainingSeconds, duration);
}

export function isPomodoroAutoRunActive(state, now = Date.now()) {
  return normalizePomodoroState(state, now).autoRun !== null;
}

export function isPomodoroAutoRunAwaitingBreak(
  state,
  now = Date.now(),
) {
  return (
    normalizePomodoroState(state, now).autoRun?.awaitingBreak === true
  );
}

export function shouldContinuePomodoroAutoRun(state, now = Date.now()) {
  const autoRun = normalizePomodoroState(state, now).autoRun;
  return autoRun !== null && autoRun.suspended === false;
}

export function pomodoroAutoRunRemainingFocusSessions(
  state,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  return normalized.autoRun === null
    ? 0
    : Math.max(
        0,
        normalized.autoRun.stopAfterFocusCount -
          normalized.completedFocusSessions,
      );
}

function stableAutoRunHash(value) {
  let hash = 2166136261;
  for (const character of value) {
    hash ^= character.codePointAt(0);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(36);
}

export function deterministicPomodoroPhaseId(
  state,
  nextMode,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  if (
    normalized.autoRun === null ||
    !Object.values(POMODORO_MODES).includes(nextMode)
  ) {
    return null;
  }
  const ordinal =
    nextMode === POMODORO_MODES.focus
      ? normalized.completedFocusSessions + 1
      : normalized.completedFocusSessions;
  const runToken = stableAutoRunHash(normalized.autoRun.runId);
  return `auto-${runToken}-${nextMode}-${ordinal}`;
}
