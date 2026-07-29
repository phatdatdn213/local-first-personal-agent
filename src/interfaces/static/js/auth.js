import { isApiKeyFailure } from "./api.js";
import { clearApiKey, saveApiKey, state } from "./state.js";
import { element } from "./ui.js";

let reloadDashboard = async () => {};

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
    setConnectionStatus("● Chưa xác thực", "blocked");
    setApiKeyStatus(
      error.status === 401
        ? "API key đang thiếu hoặc không đúng. Polling đã tạm dừng."
        : "Server chưa cấu hình API_KEY. Polling đã tạm dừng.",
    );
    return true;
  }
  setConnectionStatus("● Mất kết nối", "offline");
  return false;
}

export function markConnectionReady() {
  setConnectionStatus("● Online", "online");
  setApiKeyStatus(
    state.apiKey
      ? "API key hợp lệ và được lưu trong tab này."
      : "Kết nối hiện không yêu cầu API key.",
  );
}

async function reloadWithApiKey() {
  saveApiKey(element("apiKey").value);
  state.authBlocked = false;
  setApiKeyStatus("Đang xác thực...");
  await reloadDashboard();
}

async function forgetApiKey() {
  element("apiKey").value = "";
  clearApiKey();
  state.authBlocked = false;
  setApiKeyStatus("Đã xóa API key khỏi tab này.");
  await reloadDashboard();
}

export function initializeAuth({ reloadAll }) {
  reloadDashboard = reloadAll;
  const input = element("apiKey");
  input.value = state.apiKey;
  setApiKeyStatus(
    state.apiKey
      ? "Đã khôi phục API key của tab này."
      : "Key chỉ được lưu trong tab hiện tại.",
  );
  input.addEventListener("input", () => {
    state.authBlocked = true;
    setApiKeyStatus("Key đã thay đổi; bấm “Áp dụng và tải lại”.");
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") void reloadWithApiKey();
  });
  element("applyApiKeyButton").addEventListener("click", () => {
    void reloadWithApiKey();
  });
  element("forgetApiKeyButton").addEventListener("click", () => {
    void forgetApiKey();
  });
}
