import { api } from "./api.js";
import { createApprovalController } from "./approval-controller.js";
import { handleApiFailure } from "./auth.js";
import { showToast } from "./feedback.js";
import { getCurrentPanel } from "./navigation.js";
import {
  rememberActiveSession,
  requestedSessionMode,
  resetActiveSession,
} from "./session.js";
import { state } from "./state.js";
import { getTodoById } from "./todo-catalog.js";
import { element } from "./ui.js";

let reloadDashboard = async () => {};
let interactionInFlight = false;
let interactionRevision = 0;
let approvalController = null;

function setInteractionInFlight(value) {
  interactionInFlight = value;
  for (const id of [
    "apiKey",
    "applyApiKeyButton",
    "forgetApiKeyButton",
    "sendChatButton",
    "newSessionButton",
  ]) {
    const control = document.getElementById(id);
    if (control) control.disabled = value;
  }
  document
    .querySelectorAll(
      [
        ".approval-button",
        "[data-todo-action]",
        "[data-resource-action]",
        "[data-set-todo-reminder]",
      ].join(","),
    )
    .forEach((button) => {
      button.disabled = value;
    });
}

function beginInteraction(output) {
  if (interactionInFlight) {
    output.textContent =
      "Một yêu cầu đang được xử lý. Hãy chờ hoàn tất trước khi thao tác tiếp.";
    return false;
  }
  interactionRevision += 1;
  setInteractionInFlight(true);
  return true;
}

function finishInteraction() {
  interactionRevision += 1;
  setInteractionInFlight(false);
}

export function renderApprovals(items, { focus = true } = {}) {
  return approvalController?.render(items, { focus }) ?? 0;
}

export function pendingApprovalNotice(count) {
  const total = Math.max(0, Number(count) || 0);
  return (
    `${total} hành động đang chờ bạn kiểm tra trong mục Hành động. ` +
    "Chưa có dữ liệu nào bị thay đổi."
  );
}

async function resolveApproval(actionId, decision) {
  const output = element("actionCenterStatus");
  if (state.authBlocked) {
    output.textContent = "Hãy áp dụng API key hợp lệ trước khi duyệt hành động.";
    approvalController?.open();
    return;
  }
  if (!beginInteraction(output)) return;
  output.textContent =
    decision === "reject" ? "Đang từ chối…" : "Đang thực hiện sau khi duyệt…";
  try {
    const suffix = decision === "reject" ? "reject" : "approve";
    const options = { method: "POST" };
    if (suffix === "approve") {
      options.body = JSON.stringify({
        always_allow: decision === "always",
      });
    }
    const data = await api(
      `/approvals/${encodeURIComponent(actionId)}/${suffix}`,
      options,
    );
    rememberActiveSession(data.session_id, data.session_mode);
    const remaining = data.pending_approvals || [];
    element("chat-response").textContent = remaining.length
      ? pendingApprovalNotice(remaining.length)
      : data.response;
    renderApprovals(remaining, { focus: remaining.length > 0 });
    await reloadDashboard({ foreground: true });
    const message =
      decision === "reject"
        ? "Đã từ chối hành động. Dữ liệu không bị thay đổi."
        : data.response || "Hành động đã được thực hiện.";
    if (remaining.length) {
      approvalController?.setStatus(message);
    } else {
      showToast(message);
      approvalController?.restoreFocus();
    }
  } catch (error) {
    if (!handleApiFailure(error)) {
      output.textContent = `Không thể xử lý phê duyệt: ${error.message}`;
      approvalController?.open();
    }
  } finally {
    finishInteraction();
  }
}

async function submitMessage(message, { source = "chat" } = {}) {
  const normalizedMessage = String(message || "").trim();
  if (!normalizedMessage) return { submitted: false, reason: "empty" };

  const output =
    source === "action"
      ? element("actionCenterStatus")
      : element("chat-response");
  if (state.authBlocked) {
    output.textContent = "Hãy áp dụng API key hợp lệ trước khi gửi.";
    if (source === "action") approvalController?.open();
    return { submitted: false, reason: "auth_blocked" };
  }
  if (!beginInteraction(output)) {
    return { submitted: false, reason: "interaction_in_flight" };
  }

  const mode = requestedSessionMode();
  output.textContent =
    source === "action" ? "Đang chuẩn bị hành động…" : "Đang suy nghĩ…";
  if (source === "action") approvalController?.open();
  try {
    const data = await api("/chat", {
      method: "POST",
      body: JSON.stringify({
        message: normalizedMessage,
        session_mode: mode,
      }),
    });
    rememberActiveSession(data.session_id, data.session_mode || mode);
    const pending = data.pending_approvals || [];
    element("chat-response").textContent = pending.length
      ? pendingApprovalNotice(pending.length)
      : data.response;
    renderApprovals(pending, { focus: pending.length > 0 });

    if (source === "chat") {
      const input = element("chatInput");
      if (input.value.trim() === normalizedMessage) input.value = "";
      input.focus();
    } else if (pending.length) {
      approvalController?.setStatus(
        `${pending.length} hành động đã sẵn sàng. Hãy kiểm tra trước khi duyệt.`,
      );
    } else {
      showToast(data.response || "Yêu cầu đã được xử lý.");
      await reloadDashboard({ foreground: true });
      approvalController?.restoreFocus();
    }
    return {
      submitted: true,
      pendingApproval: pending.length > 0,
    };
  } catch (error) {
    if (error?.status === 404 && state.sessionId) {
      resetActiveSession();
      renderApprovals([]);
      output.textContent =
        "Phiên trước đã hết hạn. Hãy kiểm tra chế độ rồi gửi lại yêu cầu.";
    } else if (!handleApiFailure(error)) {
      output.textContent = `Lỗi: ${error.message}`;
    }
    if (source === "chat") element("chatInput").focus();
    if (source === "action") approvalController?.open();
    return { submitted: false, reason: "request_failed" };
  } finally {
    finishInteraction();
  }
}

export async function sendChat() {
  return submitMessage(element("chatInput").value, { source: "chat" });
}

export async function queueAgentCommand(command) {
  approvalController?.captureSource(
    getCurrentPanel(),
    document.activeElement,
  );
  return submitMessage(command, { source: "action" });
}

async function newSession() {
  const draftExists = Boolean(element("chatInput").value.trim());
  const pendingApprovalCount =
    approvalController?.getPendingCount() ?? 0;
  if (
    (draftExists || pendingApprovalCount > 0) &&
    !window.confirm(
      pendingApprovalCount > 0
        ? "Phiên này còn hành động chờ duyệt. Bắt đầu phiên mới sẽ hủy các yêu cầu đó. Tiếp tục?"
        : "Nội dung chưa gửi sẽ được giữ trên màn hình nhưng không thuộc phiên mới. Tiếp tục?",
    )
  ) {
    return;
  }

  const output = element("chat-response");
  if (!beginInteraction(output)) return;
  let previousSessionWasMissing = false;
  try {
    if (state.sessionId) {
      try {
        const deletion = await api("/session", { method: "DELETE" });
        previousSessionWasMissing = !deletion.deleted;
      } catch (error) {
        if (error?.status !== 404) {
          if (!handleApiFailure(error)) {
            output.textContent = `Không thể đóng phiên: ${error.message}`;
          }
          return;
        }
      }
    }
    resetActiveSession();
    output.textContent = previousSessionWasMissing
      ? "Phiên trước không còn trên server; đã bắt đầu phiên mới."
      : "Đã bắt đầu phiên mới.";
    renderApprovals([]);
  } finally {
    finishInteraction();
  }
}

export async function loadPendingApprovals() {
  if (!state.sessionId) {
    renderApprovals([]);
    return [];
  }
  const sessionId = state.sessionId;
  const authRevision = state.authRevision;
  const currentInteractionRevision = interactionRevision;
  try {
    const approvals = await api("/approvals");
    if (
      sessionId === state.sessionId &&
      authRevision === state.authRevision &&
      currentInteractionRevision === interactionRevision
    ) {
      renderApprovals(approvals);
    }
    return approvals;
  } catch (error) {
    if (error?.status === 404 && sessionId === state.sessionId) {
      resetActiveSession();
      renderApprovals([]);
      element("chat-response").textContent =
        "Phiên trước đã hết hạn; dashboard đã mở một phiên mới.";
      return [];
    }
    throw error;
  }
}

export function initializeChat({ reloadAll }) {
  reloadDashboard = reloadAll;
  approvalController?.destroy();
  approvalController = createApprovalController({
    closeButton: element("closeActionCenterButton"),
    container: element("approval-list"),
    countBadge: element("actionCenterCount"),
    drawer: element("actionCenter"),
    heading: element("actionCenterHeading"),
    lookupTodo: getTodoById,
    onDecision({ actionId, decision }) {
      void resolveApproval(actionId, decision);
    },
    status: element("actionCenterStatus"),
    trigger: element("actionCenterButton"),
  });
  renderApprovals([], { focus: false });

  element("sendChatButton").addEventListener("click", () => {
    void sendChat();
  });
  element("newSessionButton").addEventListener("click", () => {
    void newSession();
  });
  element("chatInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") void sendChat();
  });
}
