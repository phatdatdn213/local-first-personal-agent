import {
  element,
  escapeHtml,
  formatLocalTime,
  reminderInputValue,
  validTodoId,
} from "./ui.js";

export const TODO_VIEW_IDS = Object.freeze({
  enableNotificationsButton: "enableNotificationsButton",
  notificationStatus: "notification-status",
  reminderAlerts: "todo-reminder-alerts",
  todoList: "todos-list",
  createForm: "remoteTodoCreateForm",
  createTitle: "remoteTodoCreateTitle",
  createDescription: "remoteTodoCreateDescription",
  createDue: "remoteTodoCreateDue",
  createStatus: "remoteTodoCreateStatus",
});

export function mountTodoView(mountElement) {
  if (typeof mountElement?.replaceChildren !== "function") {
    throw new TypeError("Tasks view requires its feature mount element.");
  }
  if (mountElement.querySelector?.(`#${TODO_VIEW_IDS.todoList}`)) {
    return Object.freeze({ destroy: () => false });
  }
  const documentRef = mountElement.ownerDocument || globalThis.document;
  const toolbar = documentRef.createElement("div");
  toolbar.className = "todo-toolbar";

  const notificationButton = documentRef.createElement("button");
  notificationButton.id = TODO_VIEW_IDS.enableNotificationsButton;
  notificationButton.type = "button";
  notificationButton.className = "button button-secondary";
  notificationButton.textContent = "Bật thông báo trên máy";

  const notificationStatus = documentRef.createElement("span");
  notificationStatus.id = TODO_VIEW_IDS.notificationStatus;
  notificationStatus.className = "meta";
  notificationStatus.textContent =
    "Nhắc giờ hoạt động khi trang này đang mở; nhắc trễ sẽ hiện khi mở lại.";
  toolbar.append(notificationButton, notificationStatus);

  const createForm = documentRef.createElement("form");
  createForm.id = TODO_VIEW_IDS.createForm;
  createForm.className = "card todo-create-form";
  createForm.hidden = true;
  createForm.innerHTML = `
    <h2>Tạo công việc</h2>
    <p class="meta">Kiểm tra bản xem trước rồi chọn “Cho phép lần này”.</p>
    <label>Tiêu đề
      <input id="${TODO_VIEW_IDS.createTitle}" maxlength="256" required />
    </label>
    <label>Mô tả
      <textarea id="${TODO_VIEW_IDS.createDescription}" maxlength="2000"></textarea>
    </label>
    <label>Thời hạn
      <input id="${TODO_VIEW_IDS.createDue}" type="datetime-local" />
    </label>
    <button class="button" type="submit">Kiểm tra trước khi tạo</button>
    <p class="meta" id="${TODO_VIEW_IDS.createStatus}" aria-live="polite"></p>
  `;

  const reminderAlerts = documentRef.createElement("div");
  reminderAlerts.id = TODO_VIEW_IDS.reminderAlerts;
  const todoList = documentRef.createElement("div");
  todoList.id = TODO_VIEW_IDS.todoList;

  mountElement.replaceChildren(toolbar, createForm, reminderAlerts, todoList);
  mountElement.dataset.featureView = "tasks";
  let owned = true;
  return Object.freeze({
    destroy() {
      if (!owned) return false;
      mountElement.replaceChildren();
      delete mountElement.dataset.featureView;
      owned = false;
      return true;
    },
  });
}

function todoActionButton(label, action, todoId, danger = false) {
  const dangerClass = danger ? ' class="danger"' : "";
  return (
    `<button${dangerClass} data-todo-action="${action}" ` +
    `data-todo-id="${todoId}" type="button">${label}</button>`
  );
}

function todoCard(todo, { allowMutations = true, remoteMutations = false } = {}) {
  const todoId = Number(todo.id);
  if (!validTodoId(todoId)) return "";
  const status = ["active", "completed", "archived"].includes(todo.status)
    ? todo.status
    : todo.completed
      ? "completed"
      : "active";
  const icon = { active: "○", completed: "✓", archived: "▣" }[status];
  const schedule = [];
  if (todo.due_at) schedule.push(`Hạn: ${formatLocalTime(todo.due_at)}`);
  if (todo.remind_at) schedule.push(`Nhắc: ${formatLocalTime(todo.remind_at)}`);
  const technicalDetails = [];
  if (todo.archived_at) {
    technicalDetails.push(`Đã lưu trữ: ${formatLocalTime(todo.archived_at)}`);
  }

  let actions = "";
  if (!allowMutations) {
    actions = "";
  } else if (status === "active") {
    actions = `
      ${todoActionButton("Hoàn thành", "complete_todo", todoId)}
      ${remoteMutations ? `
        <details class="todo-edit-details">
          <summary>Sửa</summary>
          <div class="todo-edit-fields">
            <label>Tiêu đề<input data-todo-edit="title" maxlength="256" value="${escapeHtml(todo.title || "")}" /></label>
            <label>Mô tả<textarea data-todo-edit="description" maxlength="2000">${escapeHtml(todo.description || "")}</textarea></label>
            <label>Thời hạn<input data-todo-edit="due_at" type="datetime-local" value="${escapeHtml(reminderInputValue(todo.due_at))}" /></label>
            ${todoActionButton("Kiểm tra thay đổi", "update_todo", todoId)}
          </div>
        </details>
      ` : ""}
      ${remoteMutations ? "" : `<label class="todo-reminder-field" for="todo-reminder-${todoId}">
        <span>Nhắc lúc</span>
        <input id="todo-reminder-${todoId}" type="datetime-local"
               value="${escapeHtml(reminderInputValue(todo.remind_at))}" />
      </label>
      <button data-set-todo-reminder="${todoId}" type="button">Đặt nhắc</button>
      ${
        todo.remind_at
          ? todoActionButton("Gỡ nhắc", "clear_todo_reminder", todoId)
          : ""
      }`}
      ${remoteMutations ? "" : todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  } else if (status === "completed") {
    actions = `
      ${todoActionButton("Lưu trữ", "archive_todo", todoId)}
      ${remoteMutations ? "" : todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  } else {
    actions = `
      ${todoActionButton("Khôi phục", remoteMutations ? "restore_todo" : "restore_archived_todo", todoId)}
      ${remoteMutations ? "" : todoActionButton("Yêu cầu xóa", "delete_todo", todoId, true)}
    `;
  }

  return `
    <div class="card todo-card" data-todo-status="${status}">
      <h3>${icon} ${escapeHtml(todo.title)}</h3>
      ${schedule.length ? `<p class="todo-schedule">${escapeHtml(schedule.join(" · "))}</p>` : ""}
      ${(todo.description || technicalDetails.length) ? `<details class="todo-card-details">
        <summary>Chi tiết</summary>
        ${todo.description ? `<p>${escapeHtml(todo.description)}</p>` : ""}
        ${technicalDetails.length ? `<p class="meta">${escapeHtml(technicalDetails.join(" · "))}</p>` : ""}
      </details>` : ""}
      <div class="todo-actions">${actions}</div>
    </div>
  `;
}

export function renderTodos(
  items,
  { allowCreate = true, allowMutations = true, remoteMutations = false } = {},
) {
  const groups = {
    active: items.filter((item) => item.status === "active"),
    completed: items.filter((item) => item.status === "completed"),
    archived: items.filter((item) => item.status === "archived"),
  };
  const labels = {
    active: "Đang làm",
    completed: "Đã hoàn thành",
    archived: "Đã lưu trữ",
  };
  const sections = Object.entries(groups)
    .filter(([, group]) => group.length)
    .map(([status, group]) => {
      const cards = group
        .map((todo) => todoCard(todo, { allowMutations, remoteMutations }))
        .join("");
      if (status === "active") {
        return `<section class="todo-group" data-todo-group="${status}">
          <h2 class="todo-group-title">${labels[status]} (${group.length})</h2>${cards}
        </section>`;
      }
      return `<details class="todo-group todo-group-collapsible" data-todo-group="${status}">
        <summary class="todo-group-title">${labels[status]} (${group.length})</summary>${cards}
      </details>`;
    });
  element("todos-list").innerHTML = sections.length
    ? sections.join("")
    : `
      <section
        class="empty guided-empty-state"
        data-guided-empty-state="tasks"
        aria-labelledby="tasksEmptyTitle"
      >
        <strong class="guided-empty-title" id="tasksEmptyTitle">
          Bạn chưa có công việc nào.
        </strong>
        <p>Trợ lý có thể chuẩn bị một công việc để bạn xem trước và duyệt.</p>
        ${allowCreate ? `<button
          class="button"
          data-todo-empty-action="create"
          type="button"
        >Tạo công việc đầu tiên</button>` : ""}
      </section>`;
}
