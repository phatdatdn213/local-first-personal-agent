import { normalizeFocusSessionState } from "./focus-session-state-normalization.js";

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
