import { element } from "./ui.js";

const RECENT_HISTORY_LIMIT = 12;

export function focusTargetLabel(todoId, todoTitle) {
  if (todoId === null) return "Tập trung tự do";
  return todoTitle ? `${todoTitle} (#${todoId})` : `Việc #${todoId}`;
}

export function createFocusSessionView({
  documentRef = globalThis.document,
  elementById = element,
} = {}) {
  let selectionHandler = null;

  function optionForTodo(todo) {
    const option = documentRef.createElement("option");
    option.value = String(todo.id);
    option.textContent = `${todo.title} (#${todo.id})`;
    return option;
  }

  function renderSelector(model) {
    const select = elementById("focusTodoSelect");
    const freeFocus = documentRef.createElement("option");
    freeFocus.value = "";
    freeFocus.textContent = "Không gắn việc — tập trung tự do";
    select.replaceChildren(freeFocus);
    for (const todo of model.todos) select.appendChild(optionForTodo(todo));

    if (
      model.selectedTodoId !== null &&
      !model.todoIds.has(model.selectedTodoId)
    ) {
      const unavailable = documentRef.createElement("option");
      unavailable.value = String(model.selectedTodoId);
      unavailable.textContent = model.todosLoaded
        ? `Việc #${model.selectedTodoId} — không còn được thực hiện`
        : `Việc #${model.selectedTodoId} — đang chờ đồng bộ`;
      select.appendChild(unavailable);
    }
    select.value =
      model.selectedTodoId === null ? "" : String(model.selectedTodoId);
    select.disabled = model.selectionLocked;
  }

  function renderDailySummary(history) {
    const days = new Map();
    for (const record of history) {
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

    const container = elementById("focusSessionDailySummary");
    container.replaceChildren();
    for (const [day, summary] of [...days.entries()]
      .sort((left, right) => right[0] - left[0])
      .slice(0, 7)) {
      const row = documentRef.createElement("div");
      row.className = "focus-daily-item";
      const label = documentRef.createElement("strong");
      label.textContent = new Date(day).toLocaleDateString("vi-VN");
      const value = documentRef.createElement("span");
      value.className = "meta";
      value.textContent =
        `${summary.sessions} lượt tập trung · ` +
        `${Math.round(summary.durationSeconds / 60)} phút`;
      row.append(label, value);
      container.appendChild(row);
    }
  }

  function renderHistory(model) {
    elementById("focusSessionSummary").textContent =
      `Hôm nay: ${model.today.sessions} lượt tập trung · ` +
      `${Math.round(model.today.durationSeconds / 60)} phút tập trung`;
    renderDailySummary(model.history);

    const history = elementById("focusSessionHistory");
    history.replaceChildren();
    if (!model.history.length) {
      const empty = documentRef.createElement("div");
      empty.className = "empty focus-history-empty";
      empty.textContent = "Chưa có lượt tập trung hoàn thành.";
      history.appendChild(empty);
      return;
    }

    for (const record of model.history.slice(0, RECENT_HISTORY_LIMIT)) {
      const row = documentRef.createElement("div");
      row.className = "focus-history-item";
      const title = documentRef.createElement("strong");
      title.textContent = focusTargetLabel(record.todoId, record.todoTitle);
      const meta = documentRef.createElement("span");
      meta.className = "meta";
      meta.textContent =
        `${new Date(record.completedAt).toLocaleString("vi-VN", {
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
          month: "2-digit",
        })} · ${Math.round(record.durationSeconds / 60)} phút`;
      row.append(title, meta);
      history.appendChild(row);
    }
  }

  function renderGuidedEmpty(model) {
    const container = elementById("focusSessionEmptyState");
    container.replaceChildren();
    container.hidden =
      model.todosLoaded !== true ||
      model.activeSession === true ||
      model.history.length > 0;
    if (container.hidden) return;

    const title = documentRef.createElement("strong");
    title.className = "guided-empty-title";
    title.textContent = "Chưa có phiên tập trung.";
    const explanation = documentRef.createElement("p");
    explanation.textContent =
      "Chọn một việc đang làm hoặc dùng chế độ tập trung tự do.";
    const action = documentRef.createElement("button");
    action.type = "button";
    action.className = "button";
    action.textContent = "Chọn việc để tập trung";
    action.addEventListener("click", () => elementById("focusTodoSelect").focus());
    container.append(title, explanation, action);
  }

  function render(model) {
    renderGuidedEmpty(model);
    renderSelector(model);
    elementById("focusSessionCurrentTarget").textContent =
      model.currentTarget;
    renderHistory(model);
  }

  function setStatus(message, { storageAvailable = true } = {}) {
    elementById("focusSessionStatus").textContent = storageAvailable
      ? message
      : `${message} Không lưu được trong trình duyệt; dữ liệu chỉ còn ở tab này.`;
  }

  function readSelectedTodoId() {
    return elementById("focusTodoSelect").value;
  }

  function bindSelection(handler) {
    if (selectionHandler !== null) return false;
    selectionHandler = handler;
    elementById("focusTodoSelect").addEventListener("change", handler);
    return true;
  }

  function destroy() {
    if (selectionHandler !== null) {
      elementById("focusTodoSelect").removeEventListener?.(
        "change",
        selectionHandler,
      );
    }
    selectionHandler = null;
  }

  return Object.freeze({
    bindSelection,
    destroy,
    readSelectedTodoId,
    render,
    setStatus,
  });
}
