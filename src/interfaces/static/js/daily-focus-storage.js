import {
  DAILY_FOCUS_STATE_VERSION,
  DAILY_FOCUS_STORAGE_KEY,
  createDailyFocusState,
  mergeDailyFocusStates,
  normalizeDailyFocusState,
} from "./daily-focus-state.js";

function parseStoredValue(value, now) {
  if (!value) {
    return { state: createDailyFocusState(), reason: "empty" };
  }
  try {
    const parsed = JSON.parse(value);
    if (
      parsed &&
      typeof parsed === "object" &&
      !Array.isArray(parsed) &&
      parsed.version !== DAILY_FOCUS_STATE_VERSION
    ) {
      return {
        state: createDailyFocusState(),
        reason: "unsupported_version",
      };
    }
    return {
      state: normalizeDailyFocusState(parsed, now),
      reason: "loaded",
    };
  } catch (_) {
    return { state: createDailyFocusState(), reason: "corrupt" };
  }
}

export function loadDailyFocusState(now = Date.now()) {
  try {
    const parsed = parseStoredValue(
      localStorage.getItem(DAILY_FOCUS_STORAGE_KEY),
      now,
    );
    return { ...parsed, storageAvailable: true };
  } catch (_) {
    return {
      state: createDailyFocusState(),
      reason: "unavailable",
      storageAvailable: false,
    };
  }
}

export function saveDailyFocusState(state, now = Date.now()) {
  const normalized = normalizeDailyFocusState(state, now);
  try {
    const raw = localStorage.getItem(DAILY_FOCUS_STORAGE_KEY);
    const stored = parseStoredValue(raw, now);
    if (stored.reason === "unsupported_version") {
      return {
        state: normalized,
        persisted: false,
        reason: "unsupported_version",
      };
    }
    const merged = mergeDailyFocusStates(normalized, stored.state, now);
    localStorage.setItem(
      DAILY_FOCUS_STORAGE_KEY,
      JSON.stringify(merged),
    );
    return { state: merged, persisted: true, reason: "saved" };
  } catch (_) {
    return { state: normalized, persisted: false, reason: "unavailable" };
  }
}
