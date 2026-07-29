export const FOCUS_SESSION_EVENT_CONTRACT_VERSION = 1;

const listeners = new Set();

function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

function normalizedRecord(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const id = typeof value.id === "string" ? value.id.trim() : "";
  const todoId = normalizedTodoId(value.todoId);
  const todoTitle =
    todoId !== null && typeof value.todoTitle === "string"
      ? value.todoTitle.trim().slice(0, 256) || null
      : null;
  const startedAt = Number(value.startedAt);
  const completedAt = Number(value.completedAt);
  const durationSeconds = Number(value.durationSeconds);
  if (
    !id ||
    id.length > 128 ||
    !Number.isSafeInteger(startedAt) ||
    !Number.isSafeInteger(completedAt) ||
    !Number.isSafeInteger(durationSeconds) ||
    startedAt <= 0 ||
    completedAt < startedAt + durationSeconds * 1000 ||
    durationSeconds < 60 ||
    durationSeconds > 180 * 60
  ) {
    return null;
  }
  return Object.freeze({
    id,
    todoId,
    todoTitle,
    startedAt,
    completedAt,
    durationSeconds,
  });
}

export function subscribeFocusSessionCompletions(listener) {
  if (typeof listener !== "function") {
    throw new TypeError("Focus completion listener phải là function.");
  }
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function publishFocusSessionCompletion({ record, persisted }) {
  const normalized = normalizedRecord(record);
  if (normalized === null) return false;
  const event = Object.freeze({
    contractVersion: FOCUS_SESSION_EVENT_CONTRACT_VERSION,
    type: "focus_session.completed",
    occurredAt: normalized.completedAt,
    persisted: persisted === true,
    record: normalized,
  });
  for (const listener of [...listeners]) {
    try {
      listener(event);
    } catch (_) {
      // An optional dashboard feature must not interrupt focus tracking.
    }
  }
  return true;
}
