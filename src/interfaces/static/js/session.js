import {
  clearSession,
  defaultSessionMode,
  rememberSession,
  selectSessionMode,
  state,
} from "./state.js";
import { element } from "./ui.js";

export function setSessionMode(value, locked) {
  const mode = selectSessionMode(value);
  const select = element("sessionMode");
  select.value = mode;
  select.disabled = Boolean(locked);
  element("sessionModeHint").textContent = locked
    ? "Chế độ đã được khóa cho phiên hiện tại."
    : "Chế độ được khóa sau tin nhắn đầu tiên.";
}

export function initializeSession() {
  setSessionMode(state.sessionMode, Boolean(state.sessionId));
}

export function requestedSessionMode() {
  return element("sessionMode").value;
}

export function rememberActiveSession(sessionId, sessionMode) {
  if (!sessionId) return;
  rememberSession(sessionId, sessionMode);
  setSessionMode(state.sessionMode, true);
}

export function resetActiveSession() {
  clearSession();
  setSessionMode(defaultSessionMode, false);
}
