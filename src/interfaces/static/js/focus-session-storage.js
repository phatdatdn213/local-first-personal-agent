import {
  FOCUS_SESSION_STORAGE_KEY,
  createFocusSessionState,
  normalizeFocusSessionState,
} from "./focus-session-state-normalization.js";
import { mergeFocusSessionStates } from "./focus-session-state-merge.js";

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
  { closedSessionId = null, now = Date.now() } = {},
) {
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
    const merged = mergeFocusSessionStates(normalized, stored, {
      closedSessionId,
      now,
    });
    localStorage.setItem(
      FOCUS_SESSION_STORAGE_KEY,
      JSON.stringify(merged),
    );
    return { state: merged, persisted: true };
  } catch (_) {
    return { state: normalized, persisted: false };
  }
}
