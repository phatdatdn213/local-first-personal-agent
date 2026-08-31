export const FOCUS_SESSION_EVENT_CONTRACT_VERSION = 1;

const listeners = new Set();
const endListeners = new Set();

function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

function normalizedAutomationRunId(value) {
  if (typeof value !== "string") return null;
  const runId = value.trim();
  return runId && runId.length <= 128 ? runId : null;
}

function normalizedRecord(value, { allowZero = false } = {}) {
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
    durationSeconds < (allowZero ? 0 : 60) ||
    durationSeconds > 180 * 60
  ) {
    return null;
  }
  return Object.freeze({
    id,
    automationRunId: normalizedAutomationRunId(value.automationRunId),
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

export function subscribeFocusSessionEnds(listener) {
  if (typeof listener !== "function") {
    throw new TypeError("Focus end listener phải là function.");
  }
  endListeners.add(listener);
  return () => endListeners.delete(listener);
}

function publishEnd(record, persisted, endStatus) {
  const event = Object.freeze({
    contractVersion: FOCUS_SESSION_EVENT_CONTRACT_VERSION,
    type: "focus_session.ended",
    occurredAt: record.completedAt,
    persisted: persisted === true,
    record: Object.freeze({ ...record, endStatus }),
  });
  for (const listener of [...endListeners]) {
    try {
      listener(event);
    } catch (_) {
      // Activity history must not interrupt the focus lifecycle.
    }
  }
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
  publishEnd(normalized, persisted, "completed");
  return true;
}

export function publishFocusSessionEnd({ record, persisted, endStatus }) {
  const normalized = normalizedRecord(record, { allowZero: true });
  if (
    normalized === null ||
    endStatus !== "abandoned" ||
    normalized.durationSeconds < 0
  ) {
    return false;
  }
  publishEnd(normalized, persisted, endStatus);
  return true;
}
