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

  function render(items, { focus = true } = {}) {
    return controller?.render(items, { focus }) ?? 0;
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
    if (voice && !["once", "reject"].includes(decision)) {
      return approvalResolutionFailure("invalid_voice_decision");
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
      if (suffix === "approve") {
        options.body = JSON.stringify({
          always_allow: decision === "always",
        });
      }
      const data = await apiRequest(
        `/approvals/${encodeURIComponent(actionId)}/${suffix}`,
        options,
      );
      rememberSession(data.session_id, data.session_mode);
      const remaining = Array.isArray(data.pending_approvals)
        ? data.pending_approvals
        : [];
      onAssistantResponse(
        remaining.length
          ? pendingApprovalNotice(remaining.length)
          : data.response,
      );
      render(remaining, { focus: remaining.length > 0 });
      await reloadAll({
        foreground: true,
        sourcePanel: controller.getSourcePanel(),
      });
      const message = data.response ||
        (decision === "reject"
          ? "Đã từ chối hành động. Dữ liệu không bị thay đổi."
          : "Hành động đã được thực hiện.");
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

  async function loadPendingApprovals() {
    if (!currentState.sessionId) {
      render([]);
      return [];
    }
    const sessionId = currentState.sessionId;
    const authRevision = currentState.authRevision;
    const currentInteractionRevision = interactionRevision;
    try {
      const approvals = await apiRequest("/approvals");
      if (
        sessionId === currentState.sessionId &&
        authRevision === currentState.authRevision &&
        currentInteractionRevision === interactionRevision
      ) {
        render(approvals);
      }
      return approvals;
    } catch (error) {
      if (error?.status === 404 && sessionId === currentState.sessionId) {
        resetSession();
        render([]);
        onAssistantResponse(
          "Phiên trước đã hết hạn; dashboard đã mở một phiên mới.",
        );
        return [];
      }
      throw error;
    }
  }

  controller = createApprovalController({
    closeButton: requiredElement(documentRef, "closeActionCenterButton"),
    container: requiredElement(documentRef, "approval-list"),
    countBadge: requiredElement(documentRef, "actionCenterCount"),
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
  });
}
