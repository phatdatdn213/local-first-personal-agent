import { isAccessDenied, isApiKeyFailure } from "./api.js?v=20260916-todo-preview-1";
import { clearApiKey, saveApiKey, state } from "./state.js";
import { element } from "./ui.js";

let defaultController = null;
let activeConnectionView = null;
let connectionState = "ready";

export const CONNECTION_STATES = Object.freeze({
  authBlocked: "auth_blocked",
  offline: "offline",
  ready: "ready",
});

function renderConnectionState() {
  if (connectionState === CONNECTION_STATES.authBlocked) {
    activeConnectionView?.renderAuthBlocked();
  } else if (connectionState === CONNECTION_STATES.offline) {
    activeConnectionView?.renderOffline();
  } else {
    activeConnectionView?.renderReady();
  }
}

function transitionConnectionState(nextState) {
  if (!Object.values(CONNECTION_STATES).includes(nextState)) {
    throw new Error("Unknown dashboard connection state.");
  }
  connectionState = nextState;
  const root = globalThis.document?.documentElement;
  if (root?.dataset) root.dataset.dashboardConnectionState = nextState;
  renderConnectionState();
  return connectionState;
}

function setApiKeyStatus(message) {
  element("api-key-status").textContent = message;
}

function setConnectionStatus(message, connectionState) {
  const status = element("status");
  status.textContent = message;
  status.dataset.connectionState = connectionState;
}

export function handleApiFailure(error) {
  if (
    Number.isInteger(error?.authRevision) &&
    error.authRevision !== state.authRevision
  ) {
    return true;
  }
  if (isApiKeyFailure(error)) {
    state.authBlocked = true;
    clearApiKey();
    const input = document.getElementById("apiKey");
    if (input) input.value = "";
    setConnectionStatus("● Chưa kết nối", "blocked");
    setApiKeyStatus(
      error.status === 401
        ? "Mã kết nối đang thiếu hoặc không đúng. Tự động cập nhật đã tạm dừng."
        : "Trợ lý chưa nhận mã kết nối. Dữ liệu không bị thay đổi; tự động cập nhật đã tạm dừng.",
    );
    transitionConnectionState(CONNECTION_STATES.authBlocked);
    return true;
  }
  if (isAccessDenied(error)) {
    if (!state.authBlocked) {
      setConnectionStatus("● Trực tuyến", "online");
      transitionConnectionState(CONNECTION_STATES.ready);
    }
    return true;
  }
  if (state.authBlocked) {
    transitionConnectionState(CONNECTION_STATES.authBlocked);
    return true;
  }
  setConnectionStatus("● Mất kết nối", "offline");
  transitionConnectionState(CONNECTION_STATES.offline);
  return false;
}

export function markConnectionReady() {
  state.authBlocked = false;
  setConnectionStatus("● Trực tuyến", "online");
  setApiKeyStatus(
    state.apiKey
      ? "Mã kết nối hợp lệ; trình duyệt sẽ nhớ tối đa 24 giờ."
      : "Kết nối hiện không yêu cầu mã.",
  );
  transitionConnectionState(CONNECTION_STATES.ready);
}

export function getConnectionState() {
  return connectionState;
}

export function isBackgroundRefreshBlocked() {
  return (
    state.authBlocked || connectionState !== CONNECTION_STATES.ready
  );
}

export function createAuthController({
  connectionView = null,
  reloadAll = async () => {},
} = {}) {
  let initialized = false;
  let ownsConnectionView = false;
  const input = () => element("apiKey");
  const applyButton = () => element("applyApiKeyButton");
  const forgetButton = () => element("forgetApiKeyButton");

  async function reloadWithApiKey() {
    saveApiKey(input().value);
    state.authBlocked = false;
    setApiKeyStatus("Đang kết nối...");
    setConnectionStatus("● Đang kết nối", "connecting");
    await reloadAll();
  }

  async function forgetApiKey() {
    input().value = "";
    clearApiKey();
    state.authBlocked = false;
    setApiKeyStatus("Đã xóa mã kết nối khỏi trình duyệt.");
    setConnectionStatus("● Đang kết nối", "connecting");
    await reloadAll();
  }

  function handleInput() {
    // Invalidate earlier unauthenticated responses before they can erase new input.
    clearApiKey();
    state.authBlocked = true;
    setConnectionStatus("● Chưa kết nối", "blocked");
    setApiKeyStatus("Mã đã đổi; bấm “Áp dụng và tải lại”.");
    transitionConnectionState(CONNECTION_STATES.authBlocked);
  }

  function handleKeydown(event) {
    if (event.key === "Enter") void reloadWithApiKey();
  }

  function handleApply() {
    void reloadWithApiKey();
  }

  function handleForget() {
    void forgetApiKey();
  }

  function initialize() {
    if (initialized) return false;
    initialized = true;
    if (connectionView) {
      activeConnectionView = connectionView;
      ownsConnectionView = true;
      renderConnectionState();
    }
    input().value = state.apiKey;
    setApiKeyStatus(
      state.apiKey
        ? "Đã khôi phục mã kết nối còn hạn trong ngày."
        : "Mã sẽ được nhớ tối đa 24 giờ trên trình duyệt này.",
    );
    input().addEventListener("input", handleInput);
    input().addEventListener("keydown", handleKeydown);
    applyButton().addEventListener("click", handleApply);
    forgetButton().addEventListener("click", handleForget);
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    input().removeEventListener("input", handleInput);
    input().removeEventListener("keydown", handleKeydown);
    applyButton().removeEventListener("click", handleApply);
    forgetButton().removeEventListener("click", handleForget);
    if (ownsConnectionView && activeConnectionView === connectionView) {
      activeConnectionView.destroy();
      activeConnectionView = null;
      ownsConnectionView = false;
    }
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize });
}

export function initializeAuth(options = {}) {
  defaultController?.destroy();
  defaultController = createAuthController(options);
  defaultController.initialize();
  return defaultController;
}
