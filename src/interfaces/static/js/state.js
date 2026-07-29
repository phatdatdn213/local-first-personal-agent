export const storageKeys = Object.freeze({
  sessionId: "tro-li-session-id",
  sessionMode: "tro-li-session-mode",
  apiKey: "tro-li-api-key",
});

export const defaultSessionMode = "local_assistant";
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

function normalizeSessionMode(value) {
  return supportedSessionModes.includes(value) ? value : defaultSessionMode;
}

export const state = {
  sessionId: readSessionValue(storageKeys.sessionId),
  sessionMode: normalizeSessionMode(
    readSessionValue(storageKeys.sessionMode, defaultSessionMode),
  ),
  apiKey: readSessionValue(storageKeys.apiKey),
  authRevision: 0,
  authBlocked: false,
};

export function saveApiKey(value) {
  state.apiKey = String(value || "");
  state.authRevision += 1;
  writeSessionValue(storageKeys.apiKey, state.apiKey);
}

export function clearApiKey() {
  state.apiKey = "";
  state.authRevision += 1;
  writeSessionValue(storageKeys.apiKey, "");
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
