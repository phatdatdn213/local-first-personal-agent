import {
  FOCUS_SESSION_STORAGE_KEY,
  createFocusSessionState,
  normalizeFocusSessionState,
} from "./focus-session-state.js";

export function loadFocusSessionState(now = Date.now()) {
  try {
    const stored = localStorage.getItem(FOCUS_SESSION_STORAGE_KEY);
    return stored
      ? normalizeFocusSessionState(JSON.parse(stored), now)
      : createFocusSessionState();
  } catch (_) {
    return createFocusSessionState();
  }
}

export function saveFocusSessionState(
  state,
  { closedSessionId = null } = {},
) {
  const now = Date.now();
  const normalized = normalizeFocusSessionState(state, now);
  try {
    const storedValue = localStorage.getItem(FOCUS_SESSION_STORAGE_KEY);
    let stored = createFocusSessionState();
    if (storedValue) {
      try {
        stored = normalizeFocusSessionState(
          JSON.parse(storedValue),
          now,
        );
      } catch (_) {
        // A corrupt local value is replaced by the valid in-memory state.
      }
    }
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
        stored.activeSession.startedAt >
        normalized.activeSession.startedAt
      ) {
        activeSession = stored.activeSession;
      }
    }
    const merged = normalizeFocusSessionState(
      {
        ...normalized,
        activeSession,
        history: [...normalized.history, ...stored.history],
      },
      now,
    );
    localStorage.setItem(
      FOCUS_SESSION_STORAGE_KEY,
      JSON.stringify(merged),
    );
    return { state: merged, persisted: true };
  } catch (_) {
    return { state: normalized, persisted: false };
  }
}
