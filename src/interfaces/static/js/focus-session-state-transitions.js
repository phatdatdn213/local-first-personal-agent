import {
  normalizeFocusSessionState,
  normalizedAutomationRunId,
  normalizedDuration,
  normalizedSessionId,
  normalizedTimestamp,
  normalizedTitle,
  normalizedTodoId,
  parsedTodoId,
} from "./focus-session-state-normalization.js";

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
      automationRunId: normalizedAutomationRunId(
        details?.automationRunId,
      ),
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
    automationRunId: normalized.activeSession.automationRunId,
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
