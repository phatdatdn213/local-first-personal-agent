const ACTION_TO_TOOL = Object.freeze({
  archive_todo: "archive_todo",
  cancel_scheduled_task: "cancel_scheduled_task",
  clear_todo_reminder: "clear_todo_reminder",
  complete_todo: "complete_todo",
  delete_calendar_event: "delete_calendar_event",
  delete_memory: "delete_memory",
  delete_note: "delete_note",
  delete_scheduled_task: "delete_scheduled_task",
  delete_todo: "delete_todo",
  restore_archived_todo: "restore_archived_todo",
});

const SCHEDULED_ACTIVE_STATUSES = new Set([
  "blocked",
  "pending",
  "running",
]);
const SCHEDULED_TERMINAL_STATUSES = new Set([
  "cancelled",
  "completed",
  "failed",
]);

export function positiveResourceId(value) {
  if (typeof value === "number") {
    return Number.isSafeInteger(value) && value > 0 ? value : null;
  }
  if (typeof value !== "string" || !/^[1-9]\d*$/.test(value)) {
    return null;
  }
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

export function resourceCommand(action, resourceId) {
  const tool = Object.prototype.hasOwnProperty.call(ACTION_TO_TOOL, action)
    ? ACTION_TO_TOOL[action]
    : null;
  const id = positiveResourceId(resourceId);
  return tool && id !== null ? `${tool} #${id}` : null;
}

export function scheduledResourceAction(status) {
  const normalized = String(status ?? "").trim().toLowerCase();
  if (SCHEDULED_ACTIVE_STATUSES.has(normalized)) {
    return "cancel_scheduled_task";
  }
  if (SCHEDULED_TERMINAL_STATUSES.has(normalized)) {
    return "delete_scheduled_task";
  }
  return null;
}
