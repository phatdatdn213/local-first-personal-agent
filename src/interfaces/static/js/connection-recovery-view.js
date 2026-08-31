const RECOVERY_COPY = Object.freeze({
  auth_blocked: Object.freeze({
    action: "Mở cài đặt kết nối",
    description: "Nhập mã kết nối của dashboard để đọc dữ liệu trên máy này.",
    title: "Dashboard chưa kết nối",
  }),
  offline: Object.freeze({
    action: "Thử kết nối lại",
    description: "Kiểm tra dashboard đang chạy, sau đó thử lại.",
    title: "Không kết nối được với dashboard",
  }),
});

function requireCallback(value, name) {
  if (typeof value !== "function") {
    throw new TypeError(`${name} must be a function.`);
  }
  return value;
}

export function createConnectionRecoveryView({
  container = globalThis.document?.getElementById?.("connectionRecovery"),
  documentRef = globalThis.document,
  onOpenSettings = () => {},
  onRetry = async () => {},
} = {}) {
  if (!container || typeof documentRef?.createElement !== "function") {
    throw new Error("Connection recovery view requires a container and document.");
  }
  const openSettings = requireCallback(onOpenSettings, "onOpenSettings");
  const retry = requireCallback(onRetry, "onRetry");
  let actionButton = null;
  let actionHandler = null;
  let retryInFlight = false;
  let renderRevision = 0;

  function clear() {
    if (actionButton && actionHandler) {
      actionButton.removeEventListener("click", actionHandler);
    }
    actionButton = null;
    actionHandler = null;
    container.replaceChildren();
  }

  function render(state, onAction) {
    const copy = RECOVERY_COPY[state];
    if (!copy) throw new Error("Unknown connection recovery state.");
    renderRevision += 1;
    const revision = renderRevision;
    clear();

    const card = documentRef.createElement("div");
    card.className = "card connection-recovery-card";
    card.dataset.connectionRecoveryState = state;

    const content = documentRef.createElement("div");
    content.className = "connection-recovery-copy";
    const heading = documentRef.createElement("h2");
    heading.textContent = copy.title;
    const description = documentRef.createElement("p");
    description.textContent = copy.description;
    content.append(heading, description);

    const button = documentRef.createElement("button");
    button.className = "button connection-recovery-action";
    button.type = "button";
    button.textContent = copy.action;
    const handler = state === "offline"
      ? async () => {
        if (retryInFlight) return;
        retryInFlight = true;
        button.disabled = true;
        button.textContent = "Đang thử kết nối…";
        try {
          await onAction();
        } finally {
          retryInFlight = false;
          if (actionButton === button && renderRevision === revision) {
            button.disabled = false;
            button.textContent = copy.action;
          }
        }
      }
      : () => onAction();
    button.addEventListener("click", handler);
    actionButton = button;
    actionHandler = handler;
    card.append(content, button);
    container.append(card);
    container.hidden = false;
  }

  function renderReady() {
    renderRevision += 1;
    clear();
    container.hidden = true;
    delete container.dataset.connectionRecoveryState;
  }

  function renderAuthBlocked() {
    render("auth_blocked", openSettings);
  }

  function renderOffline() {
    render("offline", retry);
  }

  function destroy() {
    renderReady();
  }

  return Object.freeze({
    destroy,
    renderAuthBlocked,
    renderOffline,
    renderReady,
  });
}
