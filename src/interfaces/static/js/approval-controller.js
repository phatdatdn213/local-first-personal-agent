import { createApprovalPresenter } from "./approval-view.js";

function requiredElement(value, name) {
  if (!value) throw new TypeError(`Approval controller thiếu ${name}.`);
  return value;
}

export function createApprovalController({
  container,
  conversationBadge,
  conversationTrigger,
  countBadge,
  todayBadge,
  closeButton,
  documentRef = globalThis.document,
  drawer,
  heading,
  onDecision,
  status,
  trigger,
}) {
  requiredElement(container, "container");
  requiredElement(countBadge, "countBadge");
  requiredElement(closeButton, "closeButton");
  requiredElement(drawer, "drawer");
  requiredElement(heading, "heading");
  requiredElement(status, "status");
  requiredElement(trigger, "trigger");
  if (typeof onDecision !== "function") {
    throw new TypeError("Approval controller cần callback onDecision.");
  }

  let pendingCount = 0;
  let pendingIds = [];
  let sourcePanel = null;
  let returnFocus = null;
  const cleanups = [];
  const presenter = createApprovalPresenter(container, { onDecision });

  function listen(target, eventName, callback) {
    target.addEventListener(eventName, callback);
    cleanups.push(() => target.removeEventListener(eventName, callback));
  }

  function open({ focus = false } = {}) {
    drawer.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    conversationTrigger?.setAttribute("aria-expanded", "true");
    if (focus) heading.focus();
  }

  function restoreFocus() {
    if (
      returnFocus &&
      returnFocus.isConnected !== false &&
      (typeof returnFocus.getClientRects !== "function" || returnFocus.getClientRects().length > 0) &&
      typeof returnFocus.focus === "function"
    ) {
      returnFocus.focus();
      return;
    }
    const sourceTab = sourcePanel
      ? documentRef?.querySelector?.(`[data-panel="${sourcePanel}"]`)
      : null;
    const visibleTab = sourceTab && (typeof sourceTab.getClientRects !== "function" || sourceTab.getClientRects().length > 0);
    (visibleTab ? sourceTab : trigger).focus();
  }

  function close({ restore = true } = {}) {
    drawer.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    conversationTrigger?.setAttribute("aria-expanded", "false");
    if (restore) restoreFocus();
  }

  function setStatus(message) {
    status.textContent = String(message || "");
  }

  function updateCount(count) {
    pendingCount = Math.max(0, Number(count) || 0);
    for (const badge of [countBadge, conversationBadge, todayBadge]) {
      if (!badge) continue;
      badge.textContent = String(pendingCount);
      badge.hidden = pendingCount === 0;
    }
    trigger.classList.toggle("has-pending-action", pendingCount > 0);
  }

  function render(items, { focus = true, preserveEmpty = false } = {}) {
    const approvals = Array.isArray(items) ? items : [];
    pendingIds = approvals
      .map((item) =>
        typeof item?.id === "string" ? item.id.trim() : ""
      )
      .filter(Boolean);
    presenter.render(approvals);
    updateCount(approvals.length);
    if (approvals.length) {
      setStatus(
        `${approvals.length} hành động đang chờ. Chưa có dữ liệu nào bị thay đổi.`,
      );
      open({ focus });
    } else {
      setStatus("");
      if (!preserveEmpty) close({ restore: false });
    }
    return approvals.length;
  }

  function captureSource(panelName, focusedElement) {
    sourcePanel =
      typeof panelName === "string" && panelName ? panelName : null;
    returnFocus = focusedElement || null;
  }

  listen(trigger, "click", () => {
    if (drawer.hidden) {
      open({ focus: true });
    } else {
      close();
    }
  });
  if (conversationTrigger) {
    listen(conversationTrigger, "click", () => {
      captureSource("chat", conversationTrigger);
      if (drawer.hidden) open({ focus: true });
      else close();
    });
  }
  listen(closeButton, "click", () => close());
  listen(drawer, "keydown", (event) => {
    if (event.key === "Escape") close();
  });

  return Object.freeze({
    captureSource,
    close,
    destroy() {
      presenter.destroy();
      while (cleanups.length) cleanups.pop()();
    },
    getPendingCount() {
      return pendingCount;
    },
    getPendingIds() {
      return [...pendingIds];
    },
    getSourcePanel() {
      return sourcePanel;
    },
    open,
    render,
    restoreFocus,
    setStatus,
    statusElement: status,
  });
}
