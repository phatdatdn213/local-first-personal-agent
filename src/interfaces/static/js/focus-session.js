import {
  FOCUS_SESSION_HISTORY_LIMIT,
  FOCUS_SESSION_STORAGE_KEY,
  reconcileFocusTodoSelection,
  selectFocusTodo,
  summarizeFocusHistory,
} from "./focus-session-state.js";
import { reduceFocusSessionLifecycle } from "./focus-session-lifecycle.js";
import {
  loadFocusSessionState,
  saveFocusSessionState,
} from "./focus-session-storage.js";
import {
  publishFocusSessionCompletion,
  publishFocusSessionEnd,
} from "./focus-session-events.js";
import {
  POMODORO_EVENTS,
  subscribePomodoroEvents,
} from "./pomodoro-events.js";
import {
  createFocusSessionView,
  focusTargetLabel,
} from "./focus-session-view.js";
import { validTodoId } from "./ui.js";

let focusState = loadFocusSessionState();
let todoOptions = new Map();
let todoOptionsLoaded = false;
let storageAvailable = true;
let initialized = false;
let autoRunIsActive = () => false;
let cancelAutoRunForUnavailableTodo = () => false;
let focusSessionView = null;
let unsubscribePomodoro = null;

function selectionIsLocked() {
  try {
    return autoRunIsActive() === true;
  } catch (_) {
    return true;
  }
}

function setFocusSessionStatus(message) {
  focusSessionView?.setStatus(message, { storageAvailable });
}

function persistFocusSessionState(options = {}) {
  const result = saveFocusSessionState(focusState, options);
  focusState = result.state;
  storageAvailable = result.persisted;
  return storageAvailable;
}

function targetLabel(todoId, todoTitle) {
  return focusTargetLabel(todoId, todoTitle);
}

function renderFocusSession() {
  const active = focusState.activeSession;
  const selected = todoOptions.get(focusState.selectedTodoId);
  const now = Date.now();
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  const today = summarizeFocusHistory(
    focusState,
    start.getTime(),
    end.getTime(),
  );
  focusSessionView?.render({
    activeSession: active !== null,
    currentTarget:
      active !== null
        ? `Phần tập trung hiện tại: ${targetLabel(active.todoId, active.todoTitle)} · ` +
          `${Math.round(active.plannedSeconds / 60)} phút`
        : `Phần tập trung kế tiếp: ${targetLabel(
            focusState.selectedTodoId,
            selected?.title,
          )}`,
    history: focusState.history,
    selectedTodoId: focusState.selectedTodoId,
    selectionLocked:
      focusState.activeSession !== null || selectionIsLocked(),
    todoIds: new Set(todoOptions.keys()),
    todos: [...todoOptions.values()],
    todosLoaded: todoOptionsLoaded,
    today,
  });
}

function autoRunTodoIdFromEvent(event) {
  const value =
    event?.current?.autoRun?.todoId ??
    event?.previous?.autoRun?.todoId ??
    null;
  const todoId = Number(value);
  if (!validTodoId(todoId)) return null;
  if (todoOptionsLoaded && !todoOptions.has(todoId)) return null;
  return todoId;
}

function recoverAutoRunSelection(event) {
  const todoId = autoRunTodoIdFromEvent(event);
  if (
    todoId === null ||
    focusState.activeSession !== null ||
    focusState.selectedTodoId !== null
  ) {
    return false;
  }
  const recovered = selectFocusTodo(focusState, todoId);
  if (recovered === null) return false;
  focusState = recovered;
  return true;
}

function selectedTodoSnapshot(event) {
  const autoRunTodoId = autoRunTodoIdFromEvent(event);
  if (!todoOptionsLoaded) {
    return autoRunTodoId !== null &&
      focusState.selectedTodoId === autoRunTodoId
      ? { id: autoRunTodoId, title: null }
      : null;
  }
  const todo = todoOptions.get(focusState.selectedTodoId);
  return todo
    ? { id: todo.id, title: todo.title }
    : null;
}

function reconcileSelectionAfterSession() {
  if (!todoOptionsLoaded || selectionIsLocked()) return;
  focusState = reconcileFocusTodoSelection(
    focusState,
    todoOptions.keys(),
  );
}

function automationEnded(event) {
  return (
    event?.previous?.autoRun != null && event?.current?.autoRun == null
  );
}

function handlePomodoroEvent(event) {
  const previousSelection = focusState.selectedTodoId;
  recoverAutoRunSelection(event);
  const previousActiveSessionId =
    focusState.activeSession?.id ??
    event.previous?.phaseId ??
    event.transition?.phaseId ??
    null;
  const previousActiveSession = focusState.activeSession;
  const reduced = reduceFocusSessionLifecycle(focusState, event, {
    todo: selectedTodoSnapshot(event),
    now: Date.now(),
  });
  focusState = reduced.state;
  if (focusState.activeSession === null) {
    if (automationEnded(event)) {
      focusState = selectFocusTodo(focusState, null) ?? focusState;
    } else {
      reconcileSelectionAfterSession();
    }
  }
  const selectionChanged =
    previousSelection !== focusState.selectedTodoId;
  const closedSessionId =
    focusState.activeSession === null &&
    (reduced.outcome === "completed" ||
      reduced.outcome === "abandoned" ||
      event.type === POMODORO_EVENTS.phaseCompleted)
      ? previousActiveSessionId
      : null;
  if (
    reduced.outcome !== "unchanged" ||
    selectionChanged ||
    closedSessionId !== null
  ) {
    persistFocusSessionState({ closedSessionId });
  }
  if (reduced.outcome === "completed" && reduced.record !== null) {
    publishFocusSessionCompletion({
      record: reduced.record,
      persisted: storageAvailable,
    });
  } else if (
    reduced.outcome === "abandoned" &&
    previousActiveSession !== null &&
    [
      POMODORO_EVENTS.phaseReset,
      POMODORO_EVENTS.phaseSkipped,
      POMODORO_EVENTS.configApplied,
      POMODORO_EVENTS.cycleReset,
    ].includes(event.type)
  ) {
    const remaining = Number(event.previous?.remainingSeconds);
    const durationSeconds = Number.isFinite(remaining)
      ? Math.max(
          0,
          Math.min(
            previousActiveSession.plannedSeconds,
            previousActiveSession.plannedSeconds - Math.ceil(remaining),
          ),
        )
      : 0;
    publishFocusSessionEnd({
      record: {
        id: previousActiveSession.id,
        automationRunId: previousActiveSession.automationRunId,
        todoId: previousActiveSession.todoId,
        todoTitle: previousActiveSession.todoTitle,
        startedAt: previousActiveSession.startedAt,
        completedAt: event.occurredAt,
        durationSeconds,
      },
      persisted: storageAvailable,
      endStatus: "abandoned",
    });
  }
  const messages = {
    active: "Đã khóa mục tiêu cho phần tập trung hiện tại.",
    completed: "Đã ghi phần tập trung vào lịch sử trên máy.",
    abandoned:
      event.type === POMODORO_EVENTS.phaseSkipped
        ? "Đã bỏ qua phần tập trung; lịch sử không được tăng."
        : "Phần tập trung dở dang đã được đóng mà không tăng lịch sử.",
  };
  if (messages[reduced.outcome]) {
    setFocusSessionStatus(messages[reduced.outcome]);
  }
  renderFocusSession();
}

function selectFocusTarget() {
  if (selectionIsLocked()) {
    setFocusSessionStatus(
      "Mục tiêu đang được khóa cho tới khi chuỗi Pomodoro kết thúc hoặc bị dừng.",
    );
    renderFocusSession();
    return;
  }
  const selectedValue = focusSessionView.readSelectedTodoId();
  const updated = selectFocusTodo(focusState, selectedValue);
  if (updated === null) {
    setFocusSessionStatus("Việc được chọn không hợp lệ.");
    renderFocusSession();
    return;
  }
  focusState = updated;
  persistFocusSessionState();
  const todo = todoOptions.get(focusState.selectedTodoId);
  setFocusSessionStatus(
    `Đã chọn ${targetLabel(focusState.selectedTodoId, todo?.title)}.`,
  );
  renderFocusSession();
}

function synchronizeFocusSessionFromStorage(event) {
  if (event.key !== FOCUS_SESSION_STORAGE_KEY) return;
  focusState = loadFocusSessionState();
  storageAvailable = true;
  const previousSelection = focusState.selectedTodoId;
  if (
    todoOptionsLoaded &&
    focusState.activeSession === null &&
    !selectionIsLocked()
  ) {
    reconcileSelectionAfterSession();
  }
  if (focusState.selectedTodoId !== previousSelection) {
    persistFocusSessionState();
  }
  renderFocusSession();
  setFocusSessionStatus("Đã đồng bộ phiên tập trung từ tab khác.");
}

export function updateFocusTodoOptions(items) {
  todoOptions = new Map(
    (Array.isArray(items) ? items : [])
      .filter(
        (todo) =>
          typeof todo?.id === "number" &&
          validTodoId(todo?.id) &&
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
  todoOptionsLoaded = true;
  const previousSelection = focusState.selectedTodoId;
  if (
    previousSelection !== null &&
    !todoOptions.has(previousSelection) &&
    selectionIsLocked()
  ) {
    cancelAutoRunForUnavailableTodo(previousSelection);
  }
  if (focusState.activeSession === null) reconcileSelectionAfterSession();
  if (previousSelection !== null && focusState.selectedTodoId === null) {
    persistFocusSessionState();
    setFocusSessionStatus(
      "Việc đã chọn không còn được thực hiện; phiên sau chuyển sang tập trung tự do.",
    );
  }
  renderFocusSession();
}

export function selectFocusTodoForNextSession(todoId) {
  if (!todoOptionsLoaded) {
    return { selected: false, reason: "todos_not_loaded" };
  }
  const normalizedId = Number(todoId);
  if (!validTodoId(normalizedId) || !todoOptions.has(normalizedId)) {
    return { selected: false, reason: "todo_unavailable" };
  }
  if (focusState.activeSession !== null) {
    return { selected: false, reason: "focus_active" };
  }
  if (selectionIsLocked()) {
    return { selected: false, reason: "auto_run_active" };
  }
  const updated = selectFocusTodo(focusState, normalizedId);
  if (updated === null) {
    return { selected: false, reason: "invalid_todo" };
  }
  focusState = updated;
  const persisted = persistFocusSessionState();
  setFocusSessionStatus(
    `Đã chọn ${targetLabel(
      focusState.selectedTodoId,
      todoOptions.get(normalizedId)?.title,
    )}.`,
  );
  renderFocusSession();
  return { selected: true, persisted, reason: "selected" };
}

export function isFocusSessionActive() {
  return focusState.activeSession !== null;
}

export function getFocusSessionSnapshot(now = Date.now()) {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  const selected = todoOptions.get(focusState.selectedTodoId);
  const active = focusState.activeSession;
  return Object.freeze({
    activeSession:
      active === null
        ? null
        : Object.freeze({
            id: active.id,
            plannedSeconds: active.plannedSeconds,
            startedAt: active.startedAt,
            todoId: active.todoId,
            todoTitle: active.todoTitle,
          }),
    selectedTodo:
      selected === undefined
        ? null
        : Object.freeze({ id: selected.id, title: selected.title }),
    today: Object.freeze(
      summarizeFocusHistory(focusState, start.getTime(), end.getTime()),
    ),
  });
}

export function initializeFocusSession({
  isAutoRunActive,
  onAutoRunTargetUnavailable,
} = {}) {
  if (initialized) return false;
  initialized = true;
  focusState = loadFocusSessionState();
  focusSessionView = createFocusSessionView();
  if (typeof isAutoRunActive === "function") {
    autoRunIsActive = isAutoRunActive;
  }
  if (typeof onAutoRunTargetUnavailable === "function") {
    cancelAutoRunForUnavailableTodo = onAutoRunTargetUnavailable;
  }
  persistFocusSessionState();
  unsubscribePomodoro = subscribePomodoroEvents(handlePomodoroEvent);
  focusSessionView.bindSelection(selectFocusTarget);
  window.addEventListener("storage", synchronizeFocusSessionFromStorage);
  renderFocusSession();
  setFocusSessionStatus(
    `Lịch sử giữ tối đa ${FOCUS_SESSION_HISTORY_LIMIT} phiên trong 365 ngày.`,
  );
  return true;
}

export function destroyFocusSession() {
  if (!initialized) return false;
  unsubscribePomodoro?.();
  unsubscribePomodoro = null;
  window.removeEventListener?.("storage", synchronizeFocusSessionFromStorage);
  focusSessionView?.destroy();
  focusSessionView = null;
  autoRunIsActive = () => false;
  cancelAutoRunForUnavailableTodo = () => false;
  initialized = false;
  return true;
}
