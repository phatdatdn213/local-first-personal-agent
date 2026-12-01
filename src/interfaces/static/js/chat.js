import { api } from "./api.js";
import { pendingApprovalNotice as platformPendingApprovalNotice } from "./approval-runtime.js";
import { isReadableAssistantResponse } from "./assistant-response-policy.js";
import { handleApiFailure } from "./auth.js";
import { showToast } from "./feedback.js";
import { getCurrentPanel } from "./navigation.js";
import {
  rememberActiveSession,
  requestedSessionMode,
  resetActiveSession,
} from "./session.js";
import { state } from "./state.js";
import { element } from "./ui.js";

let reloadDashboard = async () => {};
let approvalPort = null;
let readableAssistantResponseListener = () => {};

function showLastMessage(text) {
  const message = document.getElementById("chatLastMessage");
  if (!message) return;
  message.textContent = text;
  message.hidden = !text;
}

function notifyReadableAssistantResponse(value) {
  try {
    readableAssistantResponseListener(value);
  } catch (_) {
    // Optional speech output must never break the chat workflow.
  }
}

function setChatResponse(message, { readable = false } = {}) {
  const text = String(message ?? "");
  element("chat-response").textContent = text;
  element("chatEmptyState").hidden = Boolean(text);
  notifyReadableAssistantResponse(readable ? text : "");
}

export function renderApprovals(items, { focus = true } = {}) {
  return approvalPort?.render(items, { focus }) ?? 0;
}

export function pendingApprovalNotice(count) {
  return platformPendingApprovalNotice(count);
}

async function submitMessage(message, { source = "chat" } = {}) {
  const normalizedMessage = String(message || "").trim();
  if (!normalizedMessage) return { submitted: false, reason: "empty" };
  if (source === "chat") notifyReadableAssistantResponse("");
  let pendingApprovalIdsBefore =
    approvalPort?.getPendingIds() ?? [];
  const actionSource = source !== "chat";

  const output =
    actionSource
      ? element("actionCenterStatus")
      : element("chat-response");
  if (state.authBlocked) {
    output.textContent = "Hãy nhập và áp dụng mã kết nối hợp lệ trước khi gửi.";
    if (actionSource) approvalPort?.open();
    return { submitted: false, reason: "auth_blocked" };
  }
  if (!approvalPort?.beginInteraction(output)) {
    return { submitted: false, reason: "interaction_in_flight" };
  }

  const mode = requestedSessionMode();
  if (!actionSource) {
    showLastMessage(normalizedMessage);
    element("chatEmptyState").hidden = true;
  }
  output.textContent =
    actionSource ? "Đang chuẩn bị hành động…" : "Đang suy nghĩ…";
  if (actionSource) approvalPort.open();
  try {
    if (source === "voice" && state.sessionId) {
      const current = await approvalPort.readPendingApprovals();
      if (current.length > 0) {
        output.textContent =
          "Bạn đang có hành động chờ duyệt. Hãy xử lý trên màn hình trước khi dùng lệnh ghi bằng giọng nói.";
        return { submitted: false, reason: "pending_approval_exists" };
      }
      pendingApprovalIdsBefore = [];
    }
    const data = await api("/chat", {
      method: "POST",
      body: JSON.stringify({
        message: normalizedMessage,
        session_mode: mode,
      }),
    });
    rememberActiveSession(data.session_id, data.session_mode || mode);
    const pending = data.pending_approvals || [];
    const voiceApproval = source === "voice"
      ? approvalPort.createVoiceApproval(pendingApprovalIdsBefore, pending)
      : null;
    const responseText = pending.length
      ? pendingApprovalNotice(pending.length)
      : data.response;
    setChatResponse(responseText, {
      readable: isReadableAssistantResponse({
        finished: data.finished,
        pendingApprovals: pending,
        response: responseText,
        source,
      }),
    });
    renderApprovals(pending, { focus: pending.length > 0 });

    if (!actionSource) {
      const input = element("chatInput");
      if (input.value.trim() === normalizedMessage) input.value = "";
      input.focus();
    } else if (pending.length) {
      approvalPort.setStatus(
        `${pending.length} hành động đã sẵn sàng. Hãy kiểm tra trước khi duyệt.`,
      );
    } else {
      showToast(data.response || "Yêu cầu đã được xử lý.");
      await reloadDashboard({ foreground: true });
      approvalPort.restoreFocus();
    }
    return {
      submitted: true,
      pendingApproval: pending.length > 0,
      pendingApprovalCreated:
        pending.some(
          (item) =>
            typeof item?.id === "string" &&
            !pendingApprovalIdsBefore.includes(item.id),
        ),
      voiceApproval,
    };
  } catch (error) {
    if (error?.status === 404 && state.sessionId) {
      resetActiveSession();
      showLastMessage("");
      renderApprovals([]);
      output.textContent =
        "Phiên trước đã hết hạn. Hãy kiểm tra chế độ rồi gửi lại yêu cầu.";
    } else if (!handleApiFailure(error)) {
      output.textContent = `Lỗi: ${error.message}`;
    }
    if (!actionSource) element("chatInput").focus();
    if (actionSource) approvalPort?.open();
    return { submitted: false, reason: "request_failed" };
  } finally {
    approvalPort.finishInteraction();
  }
}

export async function sendChat() {
  return submitMessage(element("chatInput").value, { source: "chat" });
}

export async function queueAgentCommand(command, { voice = false } = {}) {
  approvalPort?.captureSource(
    getCurrentPanel(),
    document.activeElement,
  );
  return submitMessage(command, { source: voice ? "voice" : "action" });
}

async function newSession() {
  const draftExists = Boolean(element("chatInput").value.trim());
  const pendingApprovalCount =
    approvalPort?.getPendingCount() ?? 0;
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
  notifyReadableAssistantResponse("");
  if (!approvalPort?.beginInteraction(output)) return;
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
    showLastMessage("");
    output.textContent = previousSessionWasMissing
      ? "Phiên trước không còn trên server; đã bắt đầu phiên mới."
      : "Đã bắt đầu phiên mới.";
    renderApprovals([]);
  } finally {
    approvalPort.finishInteraction();
  }
}

export async function loadPendingApprovals() {
  return approvalPort?.loadPendingApprovals() ?? [];
}

export function initializeChat({
  approvalPort: platformApprovalPort,
  reloadAll,
  onReadableAssistantResponse = () => {},
}) {
  if (
    !platformApprovalPort ||
    typeof platformApprovalPort.render !== "function" ||
    typeof platformApprovalPort.beginInteraction !== "function"
  ) {
    throw new TypeError("Chat cần platform approval port.");
  }
  approvalPort = platformApprovalPort;
  reloadDashboard = reloadAll;
  readableAssistantResponseListener =
    typeof onReadableAssistantResponse === "function"
      ? onReadableAssistantResponse
      : () => {};
  element("chatEmptyState").hidden = Boolean(
    element("chat-response").textContent.trim(),
  );
  element("chatEmptyAction").addEventListener("click", () => {
    element("chatInput").focus();
  });
  element("sendChatButton").addEventListener("click", () => {
    void sendChat();
  });
  element("newSessionButton").addEventListener("click", () => {
    void newSession();
  });
  element("chatInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") void sendChat();
  });
  return Object.freeze({
    setResponse(message) {
      setChatResponse(message);
    },
  });
}
