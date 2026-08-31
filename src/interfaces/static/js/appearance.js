import {
  APPEARANCE_STORAGE_KEY,
  DEFAULT_APPEARANCE_THEME_ID,
  listAvailableAppearanceThemes,
  normalizeAppearanceThemeId,
} from "./appearance-state.js";

function defaultStorage() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

export function createAppearanceController({
  documentElement = globalThis.document?.documentElement ?? null,
  eventTarget = globalThis.window ?? globalThis,
  storage = defaultStorage(),
} = {}) {
  let initialized = false;
  let persistence = "default";
  let source = "default";
  let themeId = DEFAULT_APPEARANCE_THEME_ID;
  const subscribers = new Set();
  const availableThemes = listAvailableAppearanceThemes();

  function snapshot() {
    return Object.freeze({
      availableThemes,
      persistence,
      source,
      themeId,
    });
  }

  function notify() {
    const current = snapshot();
    for (const subscriber of subscribers) subscriber(current);
    return current;
  }

  function apply(value, { changeSource = "apply" } = {}) {
    themeId = normalizeAppearanceThemeId(value);
    source = changeSource;
    documentElement?.setAttribute?.("data-appearance-theme", themeId);
    return notify();
  }

  function persist(value) {
    const normalized = normalizeAppearanceThemeId(value);
    try {
      storage?.setItem?.(APPEARANCE_STORAGE_KEY, normalized);
      persistence = storage ? "stored" : "unavailable";
    } catch {
      persistence = "unavailable";
    }
    return apply(normalized, { changeSource: "persist" });
  }

  function reset() {
    try {
      storage?.removeItem?.(APPEARANCE_STORAGE_KEY);
      persistence = storage ? "reset" : "unavailable";
    } catch {
      persistence = "unavailable";
    }
    return apply(DEFAULT_APPEARANCE_THEME_ID, { changeSource: "reset" });
  }

  function handleStorage(event) {
    if (event?.key !== APPEARANCE_STORAGE_KEY) return;
    if (event.storageArea && storage && event.storageArea !== storage) return;
    persistence = "synchronized";
    apply(event.newValue, { changeSource: "storage" });
  }

  function initialize() {
    if (initialized) return snapshot();
    initialized = true;
    let storedTheme = null;
    try {
      storedTheme = storage?.getItem?.(APPEARANCE_STORAGE_KEY) ?? null;
      persistence = storedTheme === null ? "default" : "restored";
    } catch {
      persistence = "unavailable";
    }
    eventTarget?.addEventListener?.("storage", handleStorage);
    return apply(storedTheme, { changeSource: "initialize" });
  }

  function destroy() {
    if (!initialized) return false;
    eventTarget?.removeEventListener?.("storage", handleStorage);
    initialized = false;
    return true;
  }

  function subscribe(callback) {
    if (typeof callback !== "function") {
      throw new TypeError("Appearance subscriber must be a function.");
    }
    subscribers.add(callback);
    callback(snapshot());
    return () => subscribers.delete(callback);
  }

  return Object.freeze({
    apply,
    destroy,
    getSnapshot: snapshot,
    initialize,
    persist,
    reset,
    subscribe,
  });
}
