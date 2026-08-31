export const FOCUS_SESSION_STORAGE_KEY = "tro-li-focus-sessions-v1";
export const FOCUS_SESSION_STATE_VERSION = 1;
export const FOCUS_SESSION_HISTORY_DAYS = 365;
export const FOCUS_SESSION_HISTORY_LIMIT = 2_000;

const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;
const MAX_SESSION_AGE_MS = 2 * 365 * MILLISECONDS_PER_DAY;
const MAX_TITLE_LENGTH = 256;
const MAX_SESSION_ID_LENGTH = 128;
const MAX_AUTOMATION_RUN_ID_LENGTH = 128;
const MIN_FOCUS_SECONDS = 60;
const MAX_FOCUS_SECONDS = 180 * 60;

export function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}
export function parsedTodoId(value) {
  if (
    typeof value === "string" &&
    value.trim() !== "" &&
    /^\d+$/.test(value.trim())
  ) {
    return normalizedTodoId(Number(value));
  }
  return normalizedTodoId(value);
}

export function normalizedTitle(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value !== "string") return null;
  const title = value.trim();
  return title && title.length <= MAX_TITLE_LENGTH ? title : null;
}

export function normalizedSessionId(value) {
  if (typeof value !== "string") return null;
  const sessionId = value.trim();
  return sessionId && sessionId.length <= MAX_SESSION_ID_LENGTH
    ? sessionId
    : null;
}

export function normalizedAutomationRunId(value) {
  if (typeof value !== "string") return null;
  const runId = value.trim();
  return runId && runId.length <= MAX_AUTOMATION_RUN_ID_LENGTH
    ? runId
    : null;
}

export function normalizedTimestamp(value, now) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0 &&
    value <= now + FUTURE_TOLERANCE_MS &&
    value >= now - MAX_SESSION_AGE_MS
    ? value
    : null;
}

export function normalizedDuration(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value >= MIN_FOCUS_SECONDS &&
    value <= MAX_FOCUS_SECONDS
    ? value
    : null;
}

function normalizedTodoSnapshot(todoId, todoTitle) {
  const id = normalizedTodoId(todoId);
  return {
    todoId: id,
    todoTitle: id === null ? null : normalizedTitle(todoTitle),
  };
}

function normalizeActiveSession(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const id = normalizedSessionId(value.id);
  const startedAt = normalizedTimestamp(value.startedAt, now);
  const plannedSeconds = normalizedDuration(value.plannedSeconds);
  if (id === null || startedAt === null || plannedSeconds === null) {
    return null;
  }
  return {
    id,
    automationRunId: normalizedAutomationRunId(value.automationRunId),
    ...normalizedTodoSnapshot(value.todoId, value.todoTitle),
    startedAt,
    plannedSeconds,
  };
}

function normalizeHistoryRecord(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const activeShape = normalizeActiveSession(
    {
      id: value.id,
      automationRunId: value.automationRunId,
      todoId: value.todoId,
      todoTitle: value.todoTitle,
      startedAt: value.startedAt,
      plannedSeconds: value.durationSeconds,
    },
    now,
  );
  const completedAt = normalizedTimestamp(value.completedAt, now);
  if (
    activeShape === null ||
    completedAt === null ||
    completedAt <
      activeShape.startedAt + activeShape.plannedSeconds * 1000
  ) {
    return null;
  }
  return {
    id: activeShape.id,
    automationRunId: activeShape.automationRunId,
    todoId: activeShape.todoId,
    todoTitle: activeShape.todoTitle,
    startedAt: activeShape.startedAt,
    completedAt,
    durationSeconds: activeShape.plannedSeconds,
  };
}

function normalizedHistory(value, now) {
  if (!Array.isArray(value)) return [];
  const cutoff = now - FOCUS_SESSION_HISTORY_DAYS * MILLISECONDS_PER_DAY;
  const seen = new Set();
  return value
    .map((record) => normalizeHistoryRecord(record, now))
    .filter(
      (record) =>
        record !== null && record.completedAt >= cutoff,
    )
    .sort((left, right) => right.completedAt - left.completedAt)
    .filter((record) => {
      if (seen.has(record.id)) return false;
      seen.add(record.id);
      return true;
    })
    .slice(0, FOCUS_SESSION_HISTORY_LIMIT);
}

export function createFocusSessionState() {
  return {
    version: FOCUS_SESSION_STATE_VERSION,
    selectedTodoId: null,
    activeSession: null,
    history: [],
  };
}

export function normalizeFocusSessionState(value, now = Date.now()) {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    value.version !== FOCUS_SESSION_STATE_VERSION
  ) {
    return createFocusSessionState();
  }
  const history = normalizedHistory(value.history, now);
  const activeSession = normalizeActiveSession(value.activeSession, now);
  return {
    version: FOCUS_SESSION_STATE_VERSION,
    selectedTodoId: normalizedTodoId(value.selectedTodoId),
    activeSession:
      activeSession !== null &&
      history.some((record) => record.id === activeSession.id)
        ? null
        : activeSession,
    history,
  };
}
