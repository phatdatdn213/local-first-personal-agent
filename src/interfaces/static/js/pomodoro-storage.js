import {
  LEGACY_POMODORO_STORAGE_KEY,
  POMODORO_STORAGE_KEY,
  createPomodoroState,
  normalizePomodoroState,
} from "./pomodoro-state.js";

export function loadPomodoroState(now = Date.now()) {
  try {
    const stored =
      localStorage.getItem(POMODORO_STORAGE_KEY) ??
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
    localStorage.removeItem(LEGACY_POMODORO_STORAGE_KEY);
  } catch (_) {
    // The v2 write already succeeded; a stale fallback key is harmless.
  }
  return true;
}
