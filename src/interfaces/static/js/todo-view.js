import {
  element,
  escapeHtml,
  formatLocalTime,
  reminderInputValue,
  validTodoId,
} from "./ui.js";

function todoActionButton(label, action, todoId, danger = false) {
  const dangerClass = danger ? ' class="danger"' : "";
  return (
    `<button${dangerClass} data-todo-action="${action}" ` +
    `data-todo-id="${todoId}" type="button">${label}</button>`
  );
}

function todoCard(todo) {
  const todoId = Number(todo.id);
  if (!validTodoId(todoId)) return "";
  const status = ["active", "completed", "archived"].includes(todo.status)
    ? todo.status
    : todo.completed
      ? "completed"
      : "active";
  const icon = { active: "○", completed: "✓", archived: "▣" }[status];
  const details = [];
  if (todo.due_at) details.push(`Hạn: ${formatLocalTime(todo.due_at)}`);
  if (todo.remind_at) details.push(`Nhắc: ${formatLocalTime(todo.remind_at)}`);
  if (todo.archived_at) {
    details.push(`Archive: ${formatLocalTime(todo.archived_at)}`);
  }

  let actions = "";
  if (status === "active") {
    actions = `
      ${todoActionButton("Hoàn thành", "complete_todo", todoId)}
      <label class="todo-reminder-field" for="todo-reminder-${todoId}">
        <span>Nhắc lúc</span>
        <input id="todo-reminder-${todoId}" type="datetime-local"
               value="${escapeHtml(reminderInputValue(todo.remind_at))}" />
      </label>
      <button data-set-todo-reminder="${todoId}" type="button">Đặt nhắc</button>
      ${
        todo.remind_at
          ? todoActionButton("Gỡ nhắc", "clear_todo_reminder", todoId)
          : ""
      }
      ${todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  } else if (status === "completed") {
    actions = `
      ${todoActionButton("Archive", "archive_todo", todoId)}
      ${todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  } else {
    actions = `
      ${todoActionButton("Khôi phục", "restore_archived_todo", todoId)}
      ${todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  }

  return `
    <div class="card">
      <h3>${icon} ${escapeHtml(todo.title)}</h3>
      ${todo.description ? `<p>${escapeHtml(todo.description)}</p>` : ""}
      <p class="meta">#${todoId}${
        details.length ? ` · ${escapeHtml(details.join(" · "))}` : ""
      }</p>
      <div class="todo-actions">${actions}</div>
    </div>
  `;
}

export function renderTodos(items) {
  const groups = {
    active: items.filter((item) => item.status === "active"),
    completed: items.filter((item) => item.status === "completed"),
    archived: items.filter((item) => item.status === "archived"),
  };
  const labels = {
    active: "Đang làm",
    completed: "Đã hoàn thành",
    archived: "Archive",
  };
  const sections = Object.entries(groups)
    .filter(([, group]) => group.length)
    .map(
      ([status, group]) =>
        `<h2 class="todo-group-title">${labels[status]} (${group.length})</h2>` +
        group.map(todoCard).join(""),
    );
  element("todos-list").innerHTML = sections.length
    ? sections.join("")
    : '<div class="empty">Không có việc nào</div>';
}
