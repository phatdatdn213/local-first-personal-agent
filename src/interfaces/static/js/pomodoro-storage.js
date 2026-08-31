import {
  COMPAT_POMODORO_STORAGE_KEY,
  LEGACY_POMODORO_STORAGE_KEY,
  POMODORO_STORAGE_KEY,
  PREVIOUS_POMODORO_STORAGE_KEY,
  createPomodoroState,
  normalizePomodoroState,
} from "./pomodoro-state-normalization.js";

export function loadPomodoroState(now = Date.now()) {
  try {
    const stored =
      localStorage.getItem(POMODORO_STORAGE_KEY) ??
      localStorage.getItem(PREVIOUS_POMODORO_STORAGE_KEY) ??
      localStorage.getItem(COMPAT_POMODORO_STORAGE_KEY) ??
      localStorage.getItem(LEGACY_POMODORO_STORAGE_KEY);
    return stored
      ? normalizePomodoroState(JSON.parse(stored), now)
      : createPomodoroState(undefined, now);
  } catch (_) {
    return createPomodoroState(undefined, now);
  }
}

export function savePomodoroState(state) {
  try {
    localStorage.setItem(POMODORO_STORAGE_KEY, JSON.stringify(state));
  } catch (_) {
    return false;
  }
  try {
    localStorage.removeItem(COMPAT_POMODORO_STORAGE_KEY);
    localStorage.removeItem(LEGACY_POMODORO_STORAGE_KEY);
  } catch (_) {
    // The v4 write already succeeded; stale fallback keys are harmless.
  }
  return true;
}
