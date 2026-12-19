import { api } from "./api.js";
import { createApprovalController } from "./approval-controller.js";
import { handleApiFailure } from "./auth.js";
import { showToast } from "./feedback.js";
import {
  rememberActiveSession,
  resetActiveSession,
} from "./session.js";
import { state } from "./state.js";
import {
  matchesBoundVoiceApproval,
  selectVoiceApprovalCandidate,
} from "./voice-approval-state.js";
import { createBoundVoiceApproval } from "./voice-approval-bridge.js";

function requiredElement(documentRef, id) {
  const value = documentRef?.getElementById?.(id);
  if (!value) throw new TypeError(`Approval runtime thiếu #${id}.`);
  return value;
}

function approvalResolutionFailure(reason) {
  return Object.freeze({ resolved: false, reason });
}

export function pendingApprovalNotice(count) {
  const total = Math.max(0, Number(count) || 0);
  return (
    `${total} hành động đang chờ bạn kiểm tra trong mục Hành động. ` +
    "Chưa có dữ liệu nào bị thay đổi."
  );
}

export function createApprovalRuntime({
  apiRequest = api,
  requestAllowed = () => true,
  currentState = state,
  documentRef = globalThis.document,
  failureHandler = handleApiFailure,
  onAssistantResponse = () => {},
  reloadAll = async () => {},
  rememberSession = rememberActiveSession,
  resetSession = resetActiveSession,
  toast = showToast,
} = {}) {
  let interactionInFlight = false;
  let interactionRevision = 0;
  let controller = null;
  let secretarySessionByActionId = new Map();
  const statusByAction = new Map();
  const submitted = new Set();
  const resultPanel = documentRef?.getElementById?.("actionCenterResult");
  const resultMessage = documentRef?.getElementById?.("actionCenterResultMessage");
  const foodProgress = documentRef?.getElementById?.("foodProgress");
  const foodProgressList = documentRef?.getElementById?.("foodProgressList");
  let resultAuthRevision = currentState.authRevision;
  let foodAuthRevision = currentState.authRevision;

  function publishStatus(actionId, message) {
    const target = statusByAction.get(actionId);
    if (target) target.textContent = message;
  }

  function setInteractionInFlight(value) {
    interactionInFlight = value;
    for (const id of [
      "apiKey",
      "applyApiKeyButton",
      "forgetApiKeyButton",
      "sendChatButton",
      "newSessionButton",
    ]) {
      const control = documentRef?.getElementById?.(id);
      if (control) control.disabled = value;
    }
    documentRef
      ?.querySelectorAll?.(
        [
          ".approval-button",
          "[data-todo-action]",
          "[data-resource-action]",
          "[data-set-todo-reminder]",
        ].join(","),
      )
      ?.forEach?.((button) => {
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

  function render(items, options) {
    const count = controller?.render(items, options) ?? 0;
    if (foodAuthRevision !== currentState.authRevision) renderFoodProgress([]);
    if (resultPanel && resultMessage) {
      if (resultAuthRevision !== currentState.authRevision) resultMessage.textContent = "";
      resultPanel.hidden = count > 0 || !resultMessage.textContent;
    }
    return count;
  }

  function renderFoodProgress(rows) {
    if (!foodProgress || !foodProgressList) return;
    foodAuthRevision = currentState.authRevision;
    const cards = rows.map((row) => {
      const card = documentRef.createElement("article");
      const title = documentRef.createElement("h4");
      title.textContent = row.title;
      const meta = documentRef.createElement("p");
      meta.className = "meta";
      meta.textContent = [
        row.booking, row.status, row.step,
        row.status ? (row.due ? `Hạn ${row.due}` : "Chưa có hạn") : "",
        row.todo_id ? `Todo #${row.todo_id}` : "",
      ].filter(Boolean).join(" · ");
      card.append(title, meta);
      for (const text of [
        row.posting_label && `Đăng bài · ${row.posting_label}`,
        row.payment_label && `Thanh toán · ${row.payment_label}`,
        row.approved_group && row.approved_group !== row.group
          ? `Nhóm đã duyệt · ${row.approved_group_label}` : "",
        row.detail,
        row.waiting_for ? `Chờ · ${row.waiting_for}` : "",
        row.issue,
        row.evidence,
      ].filter(Boolean)) {
        const line = documentRef.createElement("p");
        line.textContent = text;
        card.append(line);
      }
      if (typeof row.url === "string" && row.url.startsWith("obsidian://open?")) {
        const link = documentRef.createElement("a");
        link.href = row.url;
        link.textContent = "Mở hồ sơ trong Obsidian";
        card.append(link);
      }
      return card;
    });
    foodProgressList.replaceChildren(...cards);
    foodProgress.hidden = !cards.length;
  }

  async function resolveApproval(
    actionId,
    decision,
    {
      expectedAuthRevision = null,
      expectedSessionId = null,
      voice = false,
    } = {},
  ) {
    const output = controller.statusElement;
    const secretarySessionId = secretarySessionByActionId.get(actionId) ?? null;
    if (submitted.has(actionId)) {
      output.textContent = "Yêu cầu đã gửi. Kiểm tra trạng thái trước khi tạo đề xuất khác.";
      return approvalResolutionFailure("already_submitted");
    }
    if (voice && !["once", "reject"].includes(decision)) {
      return approvalResolutionFailure("invalid_voice_decision");
    }
    if (voice && secretarySessionId !== null) {
      return approvalResolutionFailure("external_approval_requires_screen");
    }
    if (currentState.authBlocked) {
      output.textContent =
        "Hãy nhập và áp dụng mã kết nối hợp lệ trước khi duyệt hành động.";
      controller.open();
      return approvalResolutionFailure("auth_blocked");
    }
    if (
      voice &&
      (currentState.sessionId !== expectedSessionId ||
        currentState.authRevision !== expectedAuthRevision)
    ) {
      output.textContent =
        "Phiên đã thay đổi; hãy kiểm tra Hành động trên màn hình trước khi duyệt.";
      controller.open();
      return approvalResolutionFailure("context_changed");
    }
    if (!beginInteraction(output)) {
      return approvalResolutionFailure("interaction_in_flight");
    }
    const decisionAuthRevision = currentState.authRevision;
    output.textContent =
      decision === "reject" ? "Đang từ chối…" : "Đang thực hiện sau khi duyệt…";
    try {
      if (voice) {
        const currentResponse = await apiRequest("/approvals");
        const current = Array.isArray(currentResponse) ? currentResponse : [];
        if (
          currentState.sessionId !== expectedSessionId ||
          currentState.authRevision !== expectedAuthRevision ||
          !matchesBoundVoiceApproval(actionId, current)
        ) {
          render(current, { focus: current.length > 0 });
          output.textContent =
            "Hành động chờ duyệt đã thay đổi; hãy kiểm tra trên màn hình.";
          controller.open();
          return approvalResolutionFailure("approval_changed");
        }
      }
      const suffix = decision === "reject" ? "reject" : "approve";
      const options = { method: "POST" };
      if (secretarySessionId !== null) {
        options.headers = { "X-Session-ID": secretarySessionId };
        options.omitSession = true;
      }
      if (suffix === "approve") {
        options.body = JSON.stringify({
          always_allow: decision === "always",
        });
      }
      submitted.add(actionId);
      const data = await apiRequest(
        `/approvals/${encodeURIComponent(actionId)}/${suffix}`,
        options,
      );
      if (data.response === "APPLIED") data.response = "Đã áp dụng vào note đã duyệt · đã xác minh đọc lại.";
      if (secretarySessionId === null) {
        rememberSession(data.session_id, data.session_mode);
      }
      const remaining = secretarySessionId === null
        ? (Array.isArray(data.pending_approvals) ? data.pending_approvals : [])
        : await loadPendingApprovals();
      onAssistantResponse(
        remaining.length
          ? pendingApprovalNotice(remaining.length)
          : data.response,
      );
      render(remaining, { focus: remaining.length > 0 });
      const message = data.response ||
        (decision === "reject"
          ? "Đã từ chối hành động. Dữ liệu không bị thay đổi."
          : "Đã nhận phản hồi. Hãy kiểm tra lại dữ liệu.");
      if (resultPanel && resultMessage && currentState.authRevision === decisionAuthRevision) {
        resultAuthRevision = decisionAuthRevision;
        resultMessage.textContent = message;
        resultPanel.hidden = remaining.length > 0;
      }
      await reloadAll({
        foreground: true,
        sourcePanel: controller.getSourcePanel(),
      });
      publishStatus(actionId, message);
      if (remaining.length) {
        controller.setStatus(message);
      } else {
        toast(message);
        controller.restoreFocus();
      }
      return Object.freeze({
        decision,
        message,
        resolved: true,
      });
    } catch (error) {
      publishStatus(actionId, `Cần kiểm tra: ${error.message}. Không tự gửi lại yêu cầu.`);
      if (!failureHandler(error)) {
        output.textContent = `Không thể xử lý phê duyệt: ${error.message}`;
        controller.open();
      }
      return approvalResolutionFailure("request_failed");
    } finally {
      finishInteraction();
    }
  }

  function createVoiceApproval(beforeIds, pending) {
    const candidate = selectVoiceApprovalCandidate(beforeIds, pending);
    if (!candidate?.actionId) return null;
    const expectedSessionId = currentState.sessionId;
    const expectedAuthRevision = currentState.authRevision;
    return createBoundVoiceApproval({
      actionId: candidate.actionId,
      currentContext: () => ({
        authRevision: currentState.authRevision,
        sessionId: currentState.sessionId,
      }),
      expectedAuthRevision,
      expectedSessionId,
      resolve(actionId, decision) {
        return resolveApproval(actionId, decision, {
          expectedAuthRevision,
          expectedSessionId,
          voice: true,
        });
      },
    });
  }

  async function readPendingApprovals({ focus = true } = {}) {
    const response = await apiRequest("/approvals");
    const approvals = Array.isArray(response) ? response : [];
    render(approvals, { focus: focus && approvals.length > 0 });
    return approvals;
  }

  function normalizeSecretaryApprovals(response) {
    if (!Array.isArray(response) || response.length > 256) {
      throw new Error("Invalid Secretary approval inbox.");
    }
    const sessions = new Map();
    const approvals = response.map((item) => {
      const sessionId = item?.session_id;
      const approval = item?.pending_approval;
      if (
        typeof sessionId !== "string" ||
        sessionId.length < 16 ||
        sessionId.length > 128 ||
        typeof approval?.id !== "string" ||
        sessions.has(approval.id)
      ) {
        throw new Error("Invalid Secretary approval inbox.");
      }
      sessions.set(approval.id, sessionId);
      return approval;
    });
    return { approvals, sessions };
  }

  async function loadPendingApprovals() {
    const sessionId = currentState.sessionId;
    const authRevision = currentState.authRevision;
    const currentInteractionRevision = interactionRevision;
    let approvals = [];
    let sessionExpired = false;
    try {
      if (sessionId) {
        try {
          const response = await apiRequest("/approvals");
          approvals = Array.isArray(response) ? response : [];
        } catch (error) {
          if (error?.status !== 404 || sessionId !== currentState.sessionId) {
            throw error;
          }
          resetSession();
          sessionExpired = true;
          onAssistantResponse(
            "Phiên trước đã hết hạn; dashboard đã mở một phiên mới.",
          );
        }
      }
      const secretary = normalizeSecretaryApprovals(
        requestAllowed("/secretary/proposals")
          ? await apiRequest("/secretary/proposals", { omitSession: true })
          : [],
      );
      const workspace = normalizeSecretaryApprovals(
        requestAllowed("/workspace-todo-proposals")
          ? await apiRequest("/workspace-todo-proposals", { omitSession: true })
          : [],
      );
      const food = foodProgress && requestAllowed("/workspace-food-progress")
        ? await apiRequest("/workspace-food-progress", { omitSession: true }).catch(
            () => [{ title: "Chưa tải được tiến độ booking Food" }],
          )
        : [];
      const combined = [...approvals, ...secretary.approvals, ...workspace.approvals];
      if (new Set(combined.map((item) => item?.id)).size !== combined.length) {
        throw new Error("Duplicate approval identity.");
      }
      const sessionIsCurrent = sessionId === currentState.sessionId ||
        (sessionExpired && !currentState.sessionId);
      if (
        sessionIsCurrent &&
        authRevision === currentState.authRevision &&
        currentInteractionRevision === interactionRevision
      ) {
        secretarySessionByActionId = new Map([...secretary.sessions, ...workspace.sessions]);
        render(combined, { preserveEmpty: true });
        renderFoodProgress(Array.isArray(food) ? food : []);
      }
      return combined;
    } catch (error) {
      secretarySessionByActionId = new Map();
      throw error;
    }
  }

  controller = createApprovalController({
    conversationBadge: documentRef.getElementById("chatDecisionCount"),
    conversationTrigger: documentRef.getElementById("chatOpenDecisions"),
    closeButton: requiredElement(documentRef, "closeActionCenterButton"),
    container: requiredElement(documentRef, "approval-list"),
    countBadge: requiredElement(documentRef, "actionCenterCount"),
    todayBadge: documentRef.getElementById("todayDecisionCount"),
    documentRef,
    drawer: requiredElement(documentRef, "actionCenter"),
    heading: requiredElement(documentRef, "actionCenterHeading"),
    onDecision({ actionId, decision }) {
      void resolveApproval(actionId, decision);
    },
    status: requiredElement(documentRef, "actionCenterStatus"),
    trigger: requiredElement(documentRef, "actionCenterButton"),
  });
  render([], { focus: false });

  return Object.freeze({
    beginInteraction,
    captureSource: controller.captureSource,
    createVoiceApproval,
    destroy: controller.destroy,
    finishInteraction,
    getInteractionRevision() {
      return interactionRevision;
    },
    getPendingCount: controller.getPendingCount,
    getPendingIds: controller.getPendingIds,
    loadPendingApprovals,
    open: controller.open,
    readPendingApprovals,
    render,
    resolve: resolveApproval,
    restoreFocus: controller.restoreFocus,
    setStatus: controller.setStatus,
    trackStatus(actionId, target) {
      if (typeof actionId === "string" && target) statusByAction.set(actionId, target);
    },
  });
}
