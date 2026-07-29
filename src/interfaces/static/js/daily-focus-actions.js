import {
  DAILY_FOCUS_OUTCOMES,
  checkInDailyFocusCompletion,
  normalizeDailyFocusState,
} from "./daily-focus-state.js";

export async function resolveDailyFocusCheckIn(
  state,
  {
    phaseId,
    outcome,
    note,
    todoId,
    todoAvailable,
  },
  {
    onRequestTodoCompletion = async () => ({
      submitted: false,
      reason: "not_configured",
    }),
    now = Date.now(),
  } = {},
) {
  const normalized = normalizeDailyFocusState(state, now);
  const candidate = checkInDailyFocusCompletion(
    normalized,
    { phaseId, outcome, note },
    now,
  );
  if (!candidate.changed) {
    return { ...candidate, requestSubmitted: false };
  }
  if (outcome === DAILY_FOCUS_OUTCOMES.completionRequested) {
    if (
      !Number.isSafeInteger(todoId) ||
      todoId <= 0 ||
      todoAvailable !== true
    ) {
      return {
        state: normalized,
        changed: false,
        reason: "todo_unavailable",
        requestSubmitted: false,
      };
    }
    let submission;
    try {
      submission = await onRequestTodoCompletion(todoId);
    } catch (_) {
      submission = null;
    }
    if (submission?.submitted !== true) {
      return {
        state: normalized,
        changed: false,
        reason: "completion_request_failed",
        requestSubmitted: false,
      };
    }
  }
  return {
    ...candidate,
    requestSubmitted:
      outcome === DAILY_FOCUS_OUTCOMES.completionRequested &&
      candidate.changed,
  };
}
