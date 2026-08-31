import {
  COMPAT_DAILY_FOCUS_STORAGE_KEY,
  DAILY_FOCUS_STATE_VERSION,
  DAILY_FOCUS_STORAGE_KEY,
  LEGACY_DAILY_FOCUS_STORAGE_KEY,
  PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
  createDailyFocusState,
  normalizeDailyFocusState,
} from "./daily-focus-state-normalization.js";
import { mergeDailyFocusStates } from "./daily-focus-state-merge.js";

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
      parsed.version !== 1 &&
      parsed.version !== 2 &&
      parsed.version !== 3 &&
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
    const current = localStorage.getItem(DAILY_FOCUS_STORAGE_KEY);
    const parsed = parseStoredValue(
      current ??
        localStorage.getItem(PREVIOUS_DAILY_FOCUS_STORAGE_KEY) ??
        localStorage.getItem(COMPAT_DAILY_FOCUS_STORAGE_KEY) ??
        localStorage.getItem(LEGACY_DAILY_FOCUS_STORAGE_KEY),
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
    let merged = mergeDailyFocusStates(normalized, stored.state, now);
    if (raw === null) {
      const fallbackRaw =
        localStorage.getItem(PREVIOUS_DAILY_FOCUS_STORAGE_KEY) ??
        localStorage.getItem(COMPAT_DAILY_FOCUS_STORAGE_KEY) ??
        localStorage.getItem(LEGACY_DAILY_FOCUS_STORAGE_KEY);
      const fallback = parseStoredValue(fallbackRaw, now);
      if (fallback.reason === "loaded") {
        merged = mergeDailyFocusStates(merged, fallback.state, now);
      }
    }
    localStorage.setItem(
      DAILY_FOCUS_STORAGE_KEY,
      JSON.stringify(merged),
    );
    return { state: merged, persisted: true, reason: "saved" };
  } catch (_) {
    return { state: normalized, persisted: false, reason: "unavailable" };
  }
}
