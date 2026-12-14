import {
  destroyDailyFocus,
  getDailyFocusSnapshot,
  initializeDailyFocus,
  updateDailyFocusTodoOptions,
} from "../../daily-focus.js";
import {
  destroyFocusSession,
  getFocusSessionSnapshot,
  initializeFocusSession,
  isFocusSessionActive,
  selectFocusTodoForNextSession,
  updateFocusTodoOptions,
} from "../../focus-session.js";
import {
  destroyPomodoroAlerts,
  initializePomodoroAlerts,
} from "../../pomodoro-alerts.js?v=20260901-ux-refresh-1";
import {
  destroyFocusSoundscape,
  initializeFocusSoundscape,
} from "../../focus-soundscape.js?v=20261203-focus-audio-12";
import {
  cancelPomodoroAutoRunForTodo,
  destroyPomodoro,
  getPomodoroSnapshot,
  initializePomodoro,
  isPomodoroAutoRunActive,
  isPomodoroAutoRunAwaitingBreak,
  startFocusPomodoro,
} from "../../pomodoro.js?v=20260815-focus-feature-1";

export function createFocusFeature({ onRequestTodoCompletion } = {}) {
  let initialized = false;
  let mountElement = null;

  function startDailyFocus(request) {
    const selection = selectFocusTodoForNextSession(request.todoId);
    return selection.selected
      ? startFocusPomodoro({
          autoRunFocusSessions: request.autoRunFocusSessions,
          autoRunId: request.autoRunId,
          autoRunTodoId: request.todoId,
        })
      : { started: false, reason: selection.reason };
  }

  function initialize({ mountElement: requestedMount = null } = {}) {
    if (initialized) return false;
    mountElement = requestedMount;
    initializeFocusSession({
      isAutoRunActive: isPomodoroAutoRunActive,
      onAutoRunTargetUnavailable: cancelPomodoroAutoRunForTodo,
    });
    initializeDailyFocus({
      isAutoRunActive: isPomodoroAutoRunActive,
      isAutoRunAwaitingBreak: isPomodoroAutoRunAwaitingBreak,
      isFocusSessionActive,
      onRequestTodoCompletion,
      onStartFocus: startDailyFocus,
    });
    initializePomodoroAlerts();
    initializeFocusSoundscape();
    initializePomodoro();
    if (mountElement) mountElement.dataset.featureView = "focus";
    initialized = true;
    return true;
  }

  function refresh({ todos = [] } = {}) {
    if (!initialized) throw new Error("Focus feature is not initialized.");
    updateFocusTodoOptions(todos);
    updateDailyFocusTodoOptions(todos);
    return Object.freeze({ options: todos });
  }

  function snapshot(now = Date.now()) {
    return Object.freeze({
      dailyFocus: getDailyFocusSnapshot(now),
      focusSession: getFocusSessionSnapshot(now),
      pomodoro: getPomodoroSnapshot(now),
    });
  }

  function destroy() {
    if (!initialized) return false;
    destroyPomodoro();
    destroyFocusSoundscape();
    destroyPomodoroAlerts();
    destroyDailyFocus();
    destroyFocusSession();
    if (mountElement) delete mountElement.dataset.featureView;
    mountElement = null;
    initialized = false;
    return true;
  }

  return Object.freeze({
    cancelPomodoroAutoRunForTodo,
    destroy,
    id: "focus",
    initialize,
    isFocusSessionActive,
    isPomodoroAutoRunActive,
    isPomodoroAutoRunAwaitingBreak,
    mountPoint: "#pomodoro",
    refresh,
    selectFocusTodoForNextSession,
    snapshot,
    startFocusPomodoro,
  });
}
