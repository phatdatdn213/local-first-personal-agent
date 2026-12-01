import { element } from "./ui.js";

const SETTINGS_IDS = Object.freeze([
  "pomodoroFocusMinutes",
  "pomodoroShortBreakMinutes",
  "pomodoroLongBreakMinutes",
  "pomodoroLongBreakEvery",
  "pomodoroApplySettingsButton",
]);

export function createPomodoroView({ elementById = element } = {}) {
  const listeners = [];

  function listen(id, type, handler) {
    const target = elementById(id);
    target.addEventListener(type, handler);
    listeners.push({ handler, target, type });
  }

  function setStatus(message, { storageAvailable = true } = {}) {
    elementById("pomodoroStatus").textContent = storageAvailable
      ? message
      : `${message} Bộ nhớ trình duyệt không khả dụng; trạng thái chỉ còn trong tab này.`;
  }

  function render(model) {
    elementById("pomodoroModeLabel").textContent = model.modeLabel;
    for (const id of ["pomodoroTimer", "dashboardFocusTime"]) {
      const timer = elementById(id);
      timer.textContent = model.formattedRemaining;
      timer.dateTime = `PT${model.remainingSeconds}S`;
    }
    elementById("dashboardFocusPhase").textContent = model.modeLabel;
    elementById("dashboardFocusClock").dataset.running = String(model.running);
    const progress = elementById("pomodoroProgress");
    progress.max = model.durationSeconds;
    progress.value = Math.max(
      0,
      model.durationSeconds - model.remainingSeconds,
    );
    elementById("pomodoroStartPauseButton").textContent =
      model.primaryActionLabel;
    elementById("pomodoroCycleCount").textContent = model.cycleSummary;

    elementById("pomodoroFocusMinutes").value = model.config.focusMinutes;
    elementById("pomodoroShortBreakMinutes").value =
      model.config.shortBreakMinutes;
    elementById("pomodoroLongBreakMinutes").value =
      model.config.longBreakMinutes;
    elementById("pomodoroLongBreakEvery").value =
      model.config.longBreakEvery;
    for (const id of SETTINGS_IDS) {
      elementById(id).disabled = model.settingsDisabled;
    }
  }

  function readConfig() {
    return Object.freeze({
      focusMinutes: elementById("pomodoroFocusMinutes").value,
      shortBreakMinutes: elementById("pomodoroShortBreakMinutes").value,
      longBreakMinutes: elementById("pomodoroLongBreakMinutes").value,
      longBreakEvery: elementById("pomodoroLongBreakEvery").value,
    });
  }

  function bind(handlers) {
    if (listeners.length) return false;
    listen("pomodoroStartPauseButton", "click", handlers.onToggle);
    listen("pomodoroResetButton", "click", handlers.onStop);
    listen("pomodoroSkipButton", "click", handlers.onSkip);
    listen("pomodoroResetCycleButton", "click", handlers.onResetCycle);
    listen(
      "pomodoroApplySettingsButton",
      "click",
      handlers.onApplySettings,
    );
    return true;
  }

  function destroy() {
    for (const { handler, target, type } of listeners) {
      target.removeEventListener?.(type, handler);
    }
    listeners.length = 0;
  }

  return Object.freeze({ bind, destroy, readConfig, render, setStatus });
}
