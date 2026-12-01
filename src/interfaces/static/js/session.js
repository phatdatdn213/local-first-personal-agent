import {
  clearSession,
  defaultSessionMode,
  rememberSession,
  selectSessionMode,
  state,
} from "./state.js";
import { element } from "./ui.js";

let localOnly = false;

export function lockSessionToLocal() {
  localOnly = true;
  element("sessionMode").querySelector('option[value="public_research"]').hidden = true;
  setSessionMode(defaultSessionMode, true);
}

export function setSessionMode(value, locked) {
  const mode = selectSessionMode(localOnly ? defaultSessionMode : value);
  const select = element("sessionMode");
  select.value = mode;
  select.disabled = localOnly || Boolean(locked);
  element("sessionModeHint").textContent = localOnly
    ? "Kết nối này sử dụng trợ lý trên máy."
    : locked
    ? "Chế độ đã được khóa cho phiên hiện tại."
    : "Chế độ được khóa sau tin nhắn đầu tiên.";
}

export function initializeSession() {
  setSessionMode(state.sessionMode, Boolean(state.sessionId));
}

export function requestedSessionMode() {
  return localOnly ? defaultSessionMode : element("sessionMode").value;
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
