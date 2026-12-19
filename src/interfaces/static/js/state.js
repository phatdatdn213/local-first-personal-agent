export const storageKeys = Object.freeze({
  sessionId: "tro-li-session-id",
  sessionMode: "tro-li-session-mode",
  apiKey: "tro-li-api-key-daily",
});

export const defaultSessionMode = "local_assistant";
export const apiKeyTtlMs = 24 * 60 * 60 * 1000;
export const supportedSessionModes = Object.freeze([
  "local_assistant",
  "public_research",
]);

function readSessionValue(key, fallback = "") {
  try {
    return sessionStorage.getItem(key) || fallback;
  } catch (_) {
    return fallback;
  }
}

function writeSessionValue(key, value) {
  try {
    if (value) {
      sessionStorage.setItem(key, value);
    } else {
      sessionStorage.removeItem(key);
    }
  } catch (_) {
    // Runtime state remains usable when browser storage is unavailable.
  }
}

function removePersistentValue(key) {
  try {
    localStorage.removeItem(key);
  } catch (_) {
    // Runtime state remains usable when persistent browser storage is unavailable.
  }
}

function readPersistentApiKey(now = Date.now()) {
  try {
    const raw = localStorage.getItem(storageKeys.apiKey);
    if (!raw) return { value: "", expiresAt: 0 };
    const saved = JSON.parse(raw);
    if (
      typeof saved?.value !== "string" ||
      !saved.value ||
      !Number.isFinite(saved.expiresAt) ||
      saved.expiresAt <= now ||
      saved.expiresAt > now + apiKeyTtlMs
    ) {
      removePersistentValue(storageKeys.apiKey);
      return { value: "", expiresAt: 0 };
    }
    return { value: saved.value, expiresAt: saved.expiresAt };
  } catch (_) {
    removePersistentValue(storageKeys.apiKey);
    return { value: "", expiresAt: 0 };
  }
}

function writePersistentApiKey(value, expiresAt) {
  try {
    if (value) {
      localStorage.setItem(storageKeys.apiKey, JSON.stringify({ value, expiresAt }));
    } else {
      localStorage.removeItem(storageKeys.apiKey);
    }
  } catch (_) {
    // The current tab remains usable when persistent browser storage is unavailable.
  }
}

function normalizeSessionMode(value) {
  return supportedSessionModes.includes(value) ? value : defaultSessionMode;
}

const restoredApiKey = readPersistentApiKey();

export const state = {
  sessionId: readSessionValue(storageKeys.sessionId),
  sessionMode: normalizeSessionMode(
    readSessionValue(storageKeys.sessionMode, defaultSessionMode),
  ),
  apiKey: restoredApiKey.value,
  apiKeyExpiresAt: restoredApiKey.expiresAt,
  authRevision: 0,
  authBlocked: false,
};

export function saveApiKey(value) {
  state.apiKey = String(value || "");
  state.apiKeyExpiresAt = state.apiKey ? Date.now() + apiKeyTtlMs : 0;
  state.authRevision += 1;
  writePersistentApiKey(state.apiKey, state.apiKeyExpiresAt);
}

export function clearApiKey() {
  state.apiKey = "";
  state.apiKeyExpiresAt = 0;
  state.authRevision += 1;
  removePersistentValue(storageKeys.apiKey);
}

export function expireApiKeyIfNeeded(now = Date.now()) {
  if (state.apiKey && state.apiKeyExpiresAt <= now) {
    clearApiKey();
    return true;
  }
  return false;
}

export function rememberSession(sessionId, sessionMode) {
  if (!sessionId) return;
  state.sessionId = String(sessionId);
  state.sessionMode = normalizeSessionMode(sessionMode || state.sessionMode);
  writeSessionValue(storageKeys.sessionId, state.sessionId);
  writeSessionValue(storageKeys.sessionMode, state.sessionMode);
}

export function clearSession() {
  state.sessionId = "";
  state.sessionMode = defaultSessionMode;
  writeSessionValue(storageKeys.sessionId, "");
  writeSessionValue(storageKeys.sessionMode, "");
}

export function selectSessionMode(value) {
  state.sessionMode = normalizeSessionMode(value);
  return state.sessionMode;
}
