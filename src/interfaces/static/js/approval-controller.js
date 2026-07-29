import { createApprovalPresenter } from "./approval-view.js";

function requiredElement(value, name) {
  if (!value) throw new TypeError(`Approval controller thiếu ${name}.`);
  return value;
}

export function createApprovalController({
  container,
  countBadge,
  closeButton,
  documentRef = globalThis.document,
  drawer,
  heading,
  lookupTodo = () => undefined,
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
    if (focus) heading.focus();
  }

  function restoreFocus() {
    if (
      returnFocus &&
      returnFocus.isConnected !== false &&
      typeof returnFocus.focus === "function"
    ) {
      returnFocus.focus();
      return;
    }
    const sourceTab = sourcePanel
      ? documentRef?.querySelector?.(`[data-panel="${sourcePanel}"]`)
      : null;
    (sourceTab || trigger).focus();
  }

  function close({ restore = true } = {}) {
    drawer.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restore) restoreFocus();
  }

  function setStatus(message) {
    status.textContent = String(message || "");
  }

  function updateCount(count) {
    pendingCount = Math.max(0, Number(count) || 0);
    countBadge.textContent = String(pendingCount);
    countBadge.hidden = pendingCount === 0;
    trigger.classList.toggle("has-pending-action", pendingCount > 0);
  }

  function enrichAction(action) {
    const todo = lookupTodo(Number(action?.arguments?.todo_id));
    return todo
      ? {
          ...action,
          display_context: `Việc cần làm số ${todo.id} — ${todo.title}`,
        }
      : action;
  }

  function render(items, { focus = true } = {}) {
    const approvals = (Array.isArray(items) ? items : []).map(enrichAction);
    presenter.render(approvals);
    updateCount(approvals.length);
    if (approvals.length) {
      setStatus(
        `${approvals.length} hành động đang chờ. Chưa có dữ liệu nào bị thay đổi.`,
      );
      open({ focus });
    } else {
      setStatus("");
      close({ restore: false });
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
    open,
    render,
    restoreFocus,
    setStatus,
    statusElement: status,
  });
}
