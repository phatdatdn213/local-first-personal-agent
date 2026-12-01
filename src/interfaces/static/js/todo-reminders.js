import { element, formatLocalTime, validTodoId } from "./ui.js";

let queueCommand = async () => {};
let notificationButton = null;

function handleNotificationClick() {
  void enableBrowserNotifications();
}

export function initializeTodoReminders({ onCommand }) {
  queueCommand = onCommand;
  if (notificationButton) return false;
  notificationButton = element("enableNotificationsButton");
  notificationButton.addEventListener("click", handleNotificationClick);
  return true;
}

export function destroyTodoReminders() {
  if (!notificationButton) return false;
  notificationButton.removeEventListener("click", handleNotificationClick);
  notificationButton = null;
  queueCommand = async () => {};
  return true;
}

export async function setTodoReminder(todoId) {
  if (!validTodoId(todoId)) return;
  const input = document.getElementById(`todo-reminder-${todoId}`);
  if (!input?.value) {
    element("notification-status").textContent =
      "Hãy chọn ngày và giờ nhắc trước.";
    return;
  }
  const parsed = new Date(input.value);
  if (Number.isNaN(parsed.getTime())) {
    element("notification-status").textContent = "Giờ nhắc không hợp lệ.";
    return;
  }
  await queueCommand(
    `set_todo_reminder #${todoId} at ${parsed.toISOString()}`,
  );
}

async function enableBrowserNotifications() {
  const status = element("notification-status");
  if (!("Notification" in window)) {
    status.textContent = "Trình duyệt này không hỗ trợ thông báo trên máy.";
    return;
  }
  try {
    const permission = await Notification.requestPermission();
    status.textContent =
      permission === "granted"
        ? "Đã bật thông báo local. Giữ dashboard mở để nhận đúng giờ."
        : "Thông báo desktop chưa được cấp; dashboard vẫn hiện cảnh báo trong trang.";
  } catch (_) {
    status.textContent =
      "Không thể bật thông báo trên máy; trang này vẫn hiện cảnh báo khi đang mở.";
  }
}

function reminderReceiptKey(todo) {
  return `tro-ly-reminded:${todo.id}:${todo.remind_at}`;
}

function updateTodoReminderBadge() {
  const count = document.querySelectorAll(".reminder-alert").length;
  const navigation = element("todos-nav");
  const label = document.getElementById("todosNavLabel") ?? navigation;
  label.textContent = count
    ? `Công việc · ${count} nhắc`
    : "Công việc";
  navigation.classList.toggle("reminder-pending", count > 0);
}

function reconcileTodoReminderAlerts(items) {
  const current = new Set(
    items
      .filter((todo) => todo.status === "active" && todo.remind_at)
      .map(reminderReceiptKey),
  );
  document
    .querySelectorAll(".reminder-alert[data-reminder-key]")
    .forEach((alert) => {
      if (!current.has(alert.dataset.reminderKey)) alert.remove();
    });
  updateTodoReminderBadge();
}

function reminderWasShown(key) {
  try {
    return Boolean(localStorage.getItem(key));
  } catch (_) {
    return false;
  }
}

function markReminderShown(key) {
  try {
    localStorage.setItem(key, "shown");
  } catch (_) {
    // In-page alert still works when browser storage is unavailable.
  }
}

function showTodoReminder(todo, reminderKey) {
  const todoId = Number(todo.id);
  const remindAt = new Date(todo.remind_at).getTime();
  if (!validTodoId(todoId) || Number.isNaN(remindAt)) return false;
  const alertId = `todo-reminder-alert-${todoId}-${remindAt}`;
  if (document.getElementById(alertId)) return false;

  const card = document.createElement("div");
  card.id = alertId;
  card.className = "card reminder-alert";
  card.setAttribute("role", "alert");
  card.dataset.reminderKey = reminderKey;
  const heading = document.createElement("h3");
  heading.textContent = `⏰ Đến giờ: ${todo.title}`;
  const meta = document.createElement("p");
  meta.className = "meta";
  meta.textContent = formatLocalTime(todo.remind_at);
  const dismiss = document.createElement("button");
  dismiss.type = "button";
  dismiss.className = "button button-secondary";
  dismiss.textContent = "Đã xem";
  dismiss.addEventListener("click", () => {
    markReminderShown(reminderKey);
    card.remove();
    updateTodoReminderBadge();
  });
  card.append(heading, meta, dismiss);
  element("todo-reminder-alerts").prepend(card);
  updateTodoReminderBadge();

  if ("Notification" in window && Notification.permission === "granted") {
    try {
      new Notification(`Đến giờ làm task #${todoId}`, {
        body: "Mở dashboard local để xem chi tiết.",
        tag: `tro-ly-todo-${todoId}-${todo.remind_at}`,
      });
      markReminderShown(reminderKey);
    } catch (_) {
      element("notification-status").textContent =
        "Desktop notification lỗi; cảnh báo vẫn được giữ trong dashboard.";
    }
  }
  return true;
}

export function checkTodoReminders(items) {
  reconcileTodoReminderAlerts(items);
  const now = Date.now();
  for (const todo of items) {
    if (todo.status !== "active" || !todo.remind_at) continue;
    const remindAt = new Date(todo.remind_at).getTime();
    if (Number.isNaN(remindAt) || remindAt > now) continue;
    const key = reminderReceiptKey(todo);
    if (reminderWasShown(key)) continue;
    showTodoReminder(todo, key);
  }
}
