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
  createInterval: "remoteTodoCreateInterval",
  repeatWeekday: "remoteTodoRepeatWeekday",
  repeatMonthday: "remoteTodoRepeatMonthday",
  repeatRules: "todoRepeatRules",
  repeatRulesList: "todoRepeatRulesList",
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
  const heading = documentRef.createElement("div");
  heading.className = "panel-heading";
  heading.innerHTML = "<h2>Công việc</h2>";
  const toolbar = documentRef.createElement("div");
  toolbar.className = "todo-toolbar";
  const notifications = documentRef.createElement("details");
  notifications.className = "card disclosure-card todo-notification-settings";
  const notificationHeading = documentRef.createElement("summary");
  notificationHeading.textContent = "Thông báo nhắc việc";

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
  notifications.append(notificationHeading, toolbar);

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
    <label hidden>Lặp lại
      <select id="${TODO_VIEW_IDS.createInterval}">
        <option value="">Không lặp</option>
        <option value="daily">Hằng ngày</option>
        <option value="weekly">Hằng tuần</option>
        <option value="monthly">Hằng tháng</option>
      </select>
    </label>
    <label hidden>Thứ lặp
      <select id="${TODO_VIEW_IDS.repeatWeekday}" disabled>
        <option value="">Chọn thứ</option>
        <option value="1">Thứ Hai</option><option value="2">Thứ Ba</option>
        <option value="3">Thứ Tư</option><option value="4">Thứ Năm</option>
        <option value="5">Thứ Sáu</option><option value="6">Thứ Bảy</option>
        <option value="7">Chủ nhật</option>
      </select>
    </label>
    <label hidden>Ngày trong tháng
      <input id="${TODO_VIEW_IDS.repeatMonthday}" type="number" min="1" max="31" step="1" disabled />
    </label>
    <button class="button" type="submit">Kiểm tra trước khi tạo</button>
    <p class="meta" id="${TODO_VIEW_IDS.createStatus}" aria-live="polite"></p>
  `;

  const reminderAlerts = documentRef.createElement("div");
  reminderAlerts.id = TODO_VIEW_IDS.reminderAlerts;
  const todoList = documentRef.createElement("div");
  todoList.id = TODO_VIEW_IDS.todoList;
  const repeatRules = documentRef.createElement("details");
  repeatRules.id = TODO_VIEW_IDS.repeatRules;
  repeatRules.className = "card disclosure-card";
  repeatRules.hidden = true;
  repeatRules.innerHTML = `<summary>Lịch lặp đã thiết lập</summary><div id="${TODO_VIEW_IDS.repeatRulesList}"></div>`;

  mountElement.replaceChildren(heading, reminderAlerts, todoList, createForm, repeatRules, notifications);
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
  if (!Number.isSafeInteger(todoId) || todoId === 0) return "";
  const mutableId = validTodoId(todoId) && todo.read_only !== true;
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
  const rawDescription = String(todo.description || "");
  const foodLink = rawDescription.match(
    /^food-(?:(?:group|step):(BK-\d{4}-\d+):[a-z0-9-]+|repeat:food-[a-z-]+:(\d{4}-\d{2}(?:-\d{2})?))(?:\n|$)/u,
  );
  const description = foodLink ? rawDescription.slice(foodLink[0].length) : rawDescription;
  if (foodLink) technicalDetails.push(foodLink[1] || `Kỳ ${foodLink[2]}`);
  if (todo.read_only === true || String(todo.source || "").startsWith("vault:")) {
    technicalDetails.push("Từ Vault · Chỉ đọc");
  }
  if (todo.archived_at) {
    technicalDetails.push(`Đã lưu trữ: ${formatLocalTime(todo.archived_at)}`);
  }

  let actions = "";
  if (!allowMutations || !mutableId) {
    actions = "";
  } else if (status === "active") {
    actions = `
      ${todoActionButton("Hoàn thành", "complete_todo", todoId)}
      ${remoteMutations ? `
        <details class="todo-edit-details">
          <summary>Sửa</summary>
          <div class="todo-edit-fields">
            <label>Tiêu đề<input data-todo-edit="title" maxlength="256" value="${escapeHtml(todo.title || "")}" /></label>
            <label>Mô tả<textarea data-todo-edit="description" maxlength="2000">${escapeHtml(description)}</textarea></label>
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
      <h4>${icon} ${escapeHtml(todo.title)}</h4>
      ${todo.daily_repeat === true ? `<p class="meta">${(
        todo.repeat_interval === "weekly" ? "Lặp hằng tuần"
          : todo.repeat_interval === "monthly" ? "Lặp hằng tháng" : "Lặp mỗi ngày"
      )}</p>` : ""}
      ${schedule.length ? `<p class="todo-schedule">${escapeHtml(schedule.join(" · "))}</p>` : ""}
      ${(description || technicalDetails.length) ? `<details class="todo-card-details">
        <summary>Chi tiết</summary>
        ${linkedVaultDescription(description)}
        ${technicalDetails.length ? `<p class="meta">${escapeHtml(technicalDetails.join(" · "))}</p>` : ""}
      </details>` : ""}
      <div class="todo-actions">${actions}${allowMutations && remoteMutations && mutableId && todo.daily_repeat === true
        ? todoActionButton("Dừng lặp", "stop_daily", todoId) : ""}</div>
    </div>
  `;
}

function linkedVaultDescription(description) {
  if (!description) return "";
  if (/^food-step:BK-\d{4}-\d+:[0-9a-f]{64}$/.test(description)) {
    return "<p>Bước từ hồ sơ Food trong Work Knowledge</p>";
  }
  const linked = /^Nguồn Obsidian: (obsidian:\/\/open\?[^\s]+)\nworkspace:(?:work_knowledge|strategist_lab):[0-9a-f]{64}$/.exec(description);
  return linked
    ? `<p><a href="${escapeHtml(linked[1])}">Mở ghi chú nguồn trong Obsidian</a></p>`
    : `<p>${escapeHtml(description)}</p>`;
}

const TODO_GROUPS = {
  all: "Tất cả",
  active: "Đang làm",
  completed: "Đã hoàn thành",
  archived: "Đã lưu trữ",
};

export function selectTodoFilter(list, status) {
  if (!Object.hasOwn(TODO_GROUPS, status)) return;
  list.dataset.todoFilter = status;
  for (const button of list.querySelectorAll("[data-todo-filter-choice]")) {
    button.setAttribute("aria-pressed", String(button.dataset.todoFilterChoice === status));
  }
  for (const group of list.querySelectorAll("[data-todo-group]")) {
    group.hidden = status !== "all" && group.dataset.todoGroup !== status;
  }
  const empty = list.querySelector("[data-todo-filter-empty]");
  if (empty) {
    empty.hidden = status === "all" || Boolean(list.querySelector(`[data-todo-group="${status}"]`));
    empty.textContent = empty.hidden ? "" : `Không có công việc trong nhóm “${TODO_GROUPS[status]}”.`;
  }
}

export function renderTodos(
  items,
  { allowCreate = true, allowMutations = true, remoteMutations = false, allowDeleteManagement = false } = {},
) {
  const list = element("todos-list");
  const groups = {
    active: items.filter((item) => item.status === "active"),
    completed: items.filter((item) => item.status === "completed"),
    archived: items.filter((item) => item.status === "archived"),
  };
  const counts = Object.fromEntries(Object.entries(groups).map(([key, value]) => [key, value.length]));
  counts.all = counts.active + counts.completed + counts.archived;
  const filters = counts.all ? `<div class="todo-filters" role="group" aria-label="Lọc theo trạng thái">
    ${Object.entries(TODO_GROUPS).map(([key, label]) =>
      `<button type="button" class="button button-secondary" data-todo-filter-choice="${key}" aria-pressed="false">${label} <span>${counts[key]}</span></button>`,
    ).join("")}
  </div><p class="empty" role="status" data-todo-filter-empty hidden></p>` : "";
  const deletion = allowDeleteManagement && counts.all
    ? '<button type="button" class="button button-secondary todo-delete-link" data-open-todo-deletion>Quản lý xóa công việc</button>'
    : "";
  const create = allowCreate
    ? '<button type="button" class="button" data-todo-create>Tạo công việc</button>'
    : "";
  const sections = Object.entries(groups)
    .filter(([, group]) => group.length)
    .map(([status, group]) => {
      const cards = group
        .map((todo) => todoCard(todo, { allowMutations, remoteMutations }))
        .join("");
      return `<section class="todo-group" data-todo-group="${status}">
        <h3 class="todo-group-title">${TODO_GROUPS[status]}</h3>${cards}
      </section>`;
    });
  list.innerHTML = sections.length
    ? `<div class="todo-list-header"><div class="todo-list-actions">${create}${deletion}</div>${filters}</div>${sections.join("")}`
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
  if (list.dataset) selectTodoFilter(list, list.dataset.todoFilter || "all");
}
