export const FOCUS_SESSION_STORAGE_KEY = "tro-li-focus-sessions-v1";
export const FOCUS_SESSION_STATE_VERSION = 1;
export const FOCUS_SESSION_HISTORY_DAYS = 365;
export const FOCUS_SESSION_HISTORY_LIMIT = 2_000;

const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;
const MAX_SESSION_AGE_MS = 2 * 365 * MILLISECONDS_PER_DAY;
const MAX_TITLE_LENGTH = 256;
const MAX_SESSION_ID_LENGTH = 128;
const MIN_FOCUS_SECONDS = 60;
const MAX_FOCUS_SECONDS = 180 * 60;

function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

function parsedTodoId(value) {
  if (
    typeof value === "string" &&
    value.trim() !== "" &&
    /^\d+$/.test(value.trim())
  ) {
    return normalizedTodoId(Number(value));
  }
  return normalizedTodoId(value);
}

function normalizedTitle(value) {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value !== "string") return null;
  const title = value.trim();
  return title && title.length <= MAX_TITLE_LENGTH ? title : null;
}

function normalizedSessionId(value) {
  if (typeof value !== "string") return null;
  const sessionId = value.trim();
  return sessionId && sessionId.length <= MAX_SESSION_ID_LENGTH
    ? sessionId
    : null;
}

function normalizedTimestamp(value, now) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0 &&
    value <= now + FUTURE_TOLERANCE_MS &&
    value >= now - MAX_SESSION_AGE_MS
    ? value
    : null;
}

function normalizedDuration(value) {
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

export function selectFocusTodo(state, todoId, now = Date.now()) {
  const normalized = normalizeFocusSessionState(state, now);
  if (normalized.activeSession !== null) return normalized;
  if (todoId === null || todoId === "") {
    return { ...normalized, selectedTodoId: null };
  }
  const selectedTodoId = parsedTodoId(todoId);
  return selectedTodoId === null
    ? null
    : { ...normalized, selectedTodoId };
}

export function reconcileFocusTodoSelection(
  state,
  availableTodoIds,
  now = Date.now(),
) {
  const normalized = normalizeFocusSessionState(state, now);
  if (
    normalized.activeSession !== null ||
    normalized.selectedTodoId === null
  ) {
    return normalized;
  }
  const available = new Set(
    Array.from(availableTodoIds || [])
      .map(parsedTodoId)
      .filter((todoId) => todoId !== null),
  );
  return available.has(normalized.selectedTodoId)
    ? normalized
    : { ...normalized, selectedTodoId: null };
}

export function beginFocusSession(state, details, now = Date.now()) {
  const normalized = normalizeFocusSessionState(state, now);
  if (normalized.activeSession !== null) return normalized;
  const id = normalizedSessionId(details?.id);
  const startedAt = normalizedTimestamp(details?.startedAt, now);
  const plannedSeconds = normalizedDuration(details?.plannedSeconds);
  if (id === null || startedAt === null || plannedSeconds === null) {
    return null;
  }

  const selectedTodoId = normalized.selectedTodoId;
  const todoMatchesSelection =
    selectedTodoId !== null &&
    normalizedTodoId(details?.todo?.id) === selectedTodoId;
  return {
    ...normalized,
    activeSession: {
      id,
      todoId: todoMatchesSelection ? selectedTodoId : null,
      todoTitle: todoMatchesSelection
        ? normalizedTitle(details.todo.title)
        : null,
      startedAt,
      plannedSeconds,
    },
  };
}

export function abandonFocusSession(state, now = Date.now()) {
  const normalized = normalizeFocusSessionState(state, now);
  return normalized.activeSession === null
    ? normalized
    : { ...normalized, activeSession: null };
}

export function completeFocusSession(
  state,
  completedAt,
  now = Date.now(),
) {
  const normalized = normalizeFocusSessionState(state, now);
  if (normalized.activeSession === null) {
    return { state: normalized, record: null };
  }
  const completionTime = normalizedTimestamp(completedAt, now);
  if (
    completionTime === null ||
    completionTime <
      normalized.activeSession.startedAt +
        normalized.activeSession.plannedSeconds * 1000
  ) {
    return { state: normalized, record: null };
  }

  const record = {
    id: normalized.activeSession.id,
    todoId: normalized.activeSession.todoId,
    todoTitle: normalized.activeSession.todoTitle,
    startedAt: normalized.activeSession.startedAt,
    completedAt: completionTime,
    durationSeconds: normalized.activeSession.plannedSeconds,
  };
  const alreadyRecorded = normalized.history.some(
    (item) => item.id === record.id,
  );
  const nextState = normalizeFocusSessionState(
    {
      ...normalized,
      activeSession: null,
      history: alreadyRecorded
        ? normalized.history
        : [record, ...normalized.history],
    },
    now,
  );
  return { state: nextState, record: alreadyRecorded ? null : record };
}

export function summarizeFocusHistory(state, startAt, endAt) {
  const start = Number(startAt);
  const end = Number(endAt);
  if (
    !Number.isSafeInteger(start) ||
    !Number.isSafeInteger(end) ||
    start >= end
  ) {
    return { sessions: 0, durationSeconds: 0 };
  }
  const normalized = normalizeFocusSessionState(state, end);
  const records = normalized.history.filter(
    (record) => record.completedAt >= start && record.completedAt < end,
  );
  return {
    sessions: records.length,
    durationSeconds: records.reduce(
      (total, record) => total + record.durationSeconds,
      0,
    ),
  };
}
