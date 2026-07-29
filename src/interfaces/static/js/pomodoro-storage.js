import {
  POMODORO_STORAGE_KEY,
  createPomodoroState,
  normalizePomodoroState,
} from "./pomodoro-state.js";

export function loadPomodoroState(now = Date.now()) {
  try {
    const stored = localStorage.getItem(POMODORO_STORAGE_KEY);
    return stored
      ? normalizePomodoroState(JSON.parse(stored), now)
      : createPomodoroState();
  } catch (_) {
    return createPomodoroState();
  }
}

export function savePomodoroState(state) {
  try {
    localStorage.setItem(POMODORO_STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch (_) {
    return false;
  }
}
