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
} from "./focus-session-events.js";
import {
  POMODORO_EVENTS,
  subscribePomodoroEvents,
} from "./pomodoro-events.js";
import { element, validTodoId } from "./ui.js";

const RECENT_HISTORY_LIMIT = 12;

let focusState = loadFocusSessionState();
let todoOptions = new Map();
let todoOptionsLoaded = false;
let storageAvailable = true;
let initialized = false;

function setFocusSessionStatus(message) {
  element("focusSessionStatus").textContent = storageAvailable
    ? message
    : `${message} localStorage không khả dụng; dữ liệu chỉ còn trong tab này.`;
}

function persistFocusSessionState(options = {}) {
  const result = saveFocusSessionState(focusState, options);
  focusState = result.state;
  storageAvailable = result.persisted;
  return storageAvailable;
}

function targetLabel(todoId, todoTitle) {
  if (todoId === null) return "Tập trung tự do";
  return todoTitle ? `${todoTitle} (#${todoId})` : `Todo #${todoId}`;
}

function optionForTodo(todo) {
  const option = document.createElement("option");
  option.value = String(todo.id);
  option.textContent = `${todo.title} (#${todo.id})`;
  return option;
}

function renderFocusSelector() {
  const select = element("focusTodoSelect");
  const freeFocus = document.createElement("option");
  freeFocus.value = "";
  freeFocus.textContent = "Không gắn Todo — tập trung tự do";
  select.replaceChildren(freeFocus);
  for (const todo of todoOptions.values()) {
    select.appendChild(optionForTodo(todo));
  }

  const selectedTodoId = focusState.selectedTodoId;
  if (
    selectedTodoId !== null &&
    !todoOptions.has(selectedTodoId)
  ) {
    const unavailable = document.createElement("option");
    unavailable.value = String(selectedTodoId);
    unavailable.textContent = todoOptionsLoaded
      ? `Todo #${selectedTodoId} — không còn active`
      : `Todo #${selectedTodoId} — đang chờ đồng bộ`;
    select.appendChild(unavailable);
  }
  select.value =
    selectedTodoId === null ? "" : String(selectedTodoId);
  select.disabled = focusState.activeSession !== null;
}

function todayRange(now) {
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const end = new Date(start);
  end.setDate(end.getDate() + 1);
  return [start.getTime(), end.getTime()];
}

function formatHistoryTime(timestamp) {
  return new Date(timestamp).toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderFocusDailySummary() {
  const days = new Map();
  for (const record of focusState.history) {
    const day = new Date(record.completedAt);
    day.setHours(0, 0, 0, 0);
    const dayKey = day.getTime();
    const summary = days.get(dayKey) ?? {
      sessions: 0,
      durationSeconds: 0,
    };
    summary.sessions += 1;
    summary.durationSeconds += record.durationSeconds;
    days.set(dayKey, summary);
  }

  const container = element("focusSessionDailySummary");
  container.replaceChildren();
  for (const [day, summary] of [...days.entries()]
    .sort((left, right) => right[0] - left[0])
    .slice(0, 7)) {
    const row = document.createElement("div");
    row.className = "focus-daily-item";
    const label = document.createElement("strong");
    label.textContent = new Date(day).toLocaleDateString("vi-VN");
    const value = document.createElement("span");
    value.className = "meta";
    value.textContent =
      `${summary.sessions} phiên · ` +
      `${Math.round(summary.durationSeconds / 60)} phút`;
    row.append(label, value);
    container.appendChild(row);
  }
}

function renderFocusHistory(now = Date.now()) {
  const [start, end] = todayRange(now);
  const summary = summarizeFocusHistory(focusState, start, end);
  element("focusSessionSummary").textContent =
    `Hôm nay: ${summary.sessions} phiên · ` +
    `${Math.round(summary.durationSeconds / 60)} phút tập trung`;
  renderFocusDailySummary();

  const history = element("focusSessionHistory");
  history.replaceChildren();
  if (!focusState.history.length) {
    const empty = document.createElement("div");
    empty.className = "empty focus-history-empty";
    empty.textContent = "Chưa có phiên focus hoàn thành.";
    history.appendChild(empty);
    return;
  }

  for (const record of focusState.history.slice(0, RECENT_HISTORY_LIMIT)) {
    const row = document.createElement("div");
    row.className = "focus-history-item";
    const title = document.createElement("strong");
    title.textContent = targetLabel(record.todoId, record.todoTitle);
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent =
      `${formatHistoryTime(record.completedAt)} · ` +
      `${Math.round(record.durationSeconds / 60)} phút`;
    row.append(title, meta);
    history.appendChild(row);
  }
}

function renderFocusSession() {
  renderFocusSelector();
  const active = focusState.activeSession;
  if (active !== null) {
    element("focusSessionCurrentTarget").textContent =
      `Phiên hiện tại: ${targetLabel(active.todoId, active.todoTitle)} · ` +
      `${Math.round(active.plannedSeconds / 60)} phút`;
  } else {
    const selected = todoOptions.get(focusState.selectedTodoId);
    element("focusSessionCurrentTarget").textContent =
      `Phiên kế tiếp: ${targetLabel(
        focusState.selectedTodoId,
        selected?.title,
      )}`;
  }
  renderFocusHistory();
}

function selectedTodoSnapshot() {
  if (!todoOptionsLoaded) return null;
  const todo = todoOptions.get(focusState.selectedTodoId);
  return todo
    ? { id: todo.id, title: todo.title }
    : null;
}

function reconcileSelectionAfterSession() {
  if (!todoOptionsLoaded) return;
  focusState = reconcileFocusTodoSelection(
    focusState,
    todoOptions.keys(),
  );
}

function handlePomodoroEvent(event) {
  const previousSelection = focusState.selectedTodoId;
  const previousActiveSessionId =
    focusState.activeSession?.id ??
    event.previous?.phaseId ??
    event.transition?.phaseId ??
    null;
  const reduced = reduceFocusSessionLifecycle(focusState, event, {
    todo: selectedTodoSnapshot(),
    now: Date.now(),
  });
  focusState = reduced.state;
  if (focusState.activeSession === null) reconcileSelectionAfterSession();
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
  }
  const messages = {
    active: "Đã khóa mục tiêu cho phiên focus hiện tại.",
    completed: "Đã ghi một phiên focus vào lịch sử local.",
    abandoned:
      event.type === POMODORO_EVENTS.phaseSkipped
        ? "Đã bỏ qua phiên focus; lịch sử không được tăng."
        : "Phiên focus dở dang đã được đóng mà không tăng lịch sử.",
  };
  if (messages[reduced.outcome]) {
    setFocusSessionStatus(messages[reduced.outcome]);
  }
  renderFocusSession();
}

function selectFocusTarget() {
  const selectedValue = element("focusTodoSelect").value;
  const updated = selectFocusTodo(focusState, selectedValue);
  if (updated === null) {
    setFocusSessionStatus("Todo được chọn không hợp lệ.");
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
  if (todoOptionsLoaded && focusState.activeSession === null) {
    reconcileSelectionAfterSession();
  }
  if (focusState.selectedTodoId !== previousSelection) {
    persistFocusSessionState();
  }
  renderFocusSession();
  setFocusSessionStatus("Đã đồng bộ Focus Session từ tab khác.");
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
  if (focusState.activeSession === null) reconcileSelectionAfterSession();
  if (previousSelection !== null && focusState.selectedTodoId === null) {
    persistFocusSessionState();
    setFocusSessionStatus(
      "Todo đã chọn không còn active; phiên kế tiếp chuyển sang tập trung tự do.",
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

export function initializeFocusSession() {
  if (initialized) return;
  initialized = true;
  persistFocusSessionState();
  subscribePomodoroEvents(handlePomodoroEvent);
  element("focusTodoSelect").addEventListener("change", selectFocusTarget);
  window.addEventListener("storage", synchronizeFocusSessionFromStorage);
  renderFocusSession();
  setFocusSessionStatus(
    `Lịch sử giữ tối đa ${FOCUS_SESSION_HISTORY_LIMIT} phiên trong 365 ngày.`,
  );
}
