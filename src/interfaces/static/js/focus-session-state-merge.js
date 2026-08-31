import {
  createFocusSessionState,
  normalizeFocusSessionState,
} from "./focus-session-state-normalization.js";

export function mergeFocusSessionStates(
  state,
  storedState,
  { closedSessionId = null, now = Date.now() } = {},
) {
  const normalized = normalizeFocusSessionState(state, now);
  const stored = normalizeFocusSessionState(
    storedState ?? createFocusSessionState(),
    now,
  );
  let activeSession = normalized.activeSession;
  if (normalized.activeSession === null && stored.activeSession !== null) {
    const storedWasClosed =
      stored.activeSession.id === closedSessionId ||
      normalized.history.some(
        (record) => record.id === stored.activeSession.id,
      );
    activeSession = storedWasClosed ? null : stored.activeSession;
  } else if (
    normalized.activeSession !== null &&
    stored.activeSession !== null
  ) {
    if (stored.activeSession.id === normalized.activeSession.id) {
      activeSession = stored.activeSession;
    } else if (
      stored.activeSession.startedAt > normalized.activeSession.startedAt
    ) {
      activeSession = stored.activeSession;
    }
  }
  return normalizeFocusSessionState(
    {
      ...normalized,
      activeSession,
      history: [...normalized.history, ...stored.history],
    },
    now,
  );
}
