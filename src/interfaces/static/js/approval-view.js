const DECISIONS = new Set(["once", "always", "reject"]);
const MAX_PRESENTATION_FIELDS = 12;
const MAX_TITLE_CHARS = 180;
const MAX_DESCRIPTION_CHARS = 500;
const MAX_FIELD_LABEL_CHARS = 80;
const MAX_FIELD_VALUE_CHARS = 1200;
const MAX_DIFF_CHARS = 512 * 1024;

function escapeHtml(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;",
      })[character],
  );
}

function plainText(value, limit) {
  if (typeof value !== "string") return "";
  return value
    .replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/gu, " ")
    .replace(/\s+/gu, " ")
    .trim()
    .slice(0, limit);
}

function fallbackPresentation() {
  return Object.freeze({
    title: "Hành động chưa có mô tả an toàn",
    description:
      "Giao diện chưa thể giải thích rõ hành động này bằng ngôn ngữ tự nhiên. Hành động chưa được thực hiện; hãy từ chối.",
    impact:
      "Hệ thống chưa xác định được tác động nên không thể đề nghị bạn cho phép.",
    fields: [],
    canApprove: false,
  });
}

function normalizedPresentation(value) {
  if (!value || typeof value !== "object") return fallbackPresentation();
  const title = plainText(value.title, MAX_TITLE_CHARS);
  const description = plainText(
    value.description,
    MAX_DESCRIPTION_CHARS,
  );
  const impact = plainText(value.impact, MAX_DESCRIPTION_CHARS);
  if (!title || !description || !impact || typeof value.can_approve !== "boolean") {
    return fallbackPresentation();
  }
  if (Array.isArray(value.fields) && value.fields.length > MAX_PRESENTATION_FIELDS) return fallbackPresentation();
  let invalidDiff = false;
  const fields = (Array.isArray(value.fields) ? value.fields : [])
    .slice(0, MAX_PRESENTATION_FIELDS)
    .map((field) => {
      if (!field || typeof field !== "object") return null;
      const label = plainText(field.label, MAX_FIELD_LABEL_CHARS);
      const diff = field.format === "diff";
      if (diff && (
        typeof field.value !== "string" || !field.value.length ||
        field.value.length > MAX_DIFF_CHARS ||
        /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u.test(field.value)
      )) {
        invalidDiff = true;
        return null;
      }
      const fieldValue = diff ? field.value : plainText(field.value, MAX_FIELD_VALUE_CHARS);
      return label && fieldValue ? Object.freeze({ label, value: fieldValue, diff, detail: field.detail === true }) : null;
    })
    .filter(Boolean);
  if (invalidDiff) return fallbackPresentation();
  return Object.freeze({
    title,
    description,
    impact,
    fields,
    canApprove: value.can_approve === true,
    destructive: value.destructive === true,
    approveLabel: plainText(value.approve_label, 80) ||
      (value.destructive === true ? "Xóa vĩnh viễn" : "Cho phép lần này"),
  });
}

function normalizedAction(action) {
  if (!action || typeof action !== "object") return null;
  const id = String(action.id ?? "").trim();
  if (!id) return null;
  const presentation = normalizedPresentation(action.presentation);
  return {
    id,
    title: presentation.title,
    description: presentation.description,
    fields: presentation.fields,
    context:
      typeof action.display_context === "string"
        ? action.display_context.trim().slice(0, 500)
        : "",
    impact: presentation.impact,
    canApprove: presentation.canApprove,
    destructive: presentation.destructive,
    approveLabel: presentation.approveLabel,
    allowAlways:
      presentation.canApprove && action.allow_always === true,
  };
}

function decisionButton(label, decision, actionId, danger = false) {
  const dangerClass = danger ? " button-danger" : "";
  return (
    `<button class="button button-secondary approval-button${dangerClass}" ` +
    `type="button" data-approval-decision="${decision}" ` +
    `data-approval-id="${escapeHtml(actionId)}">${label}</button>`
  );
}

function approvalCard(action) {
  const allowOnceButton = action.canApprove
    ? decisionButton(escapeHtml(action.approveLabel), "once", action.id, action.destructive)
    : "";
  const alwaysButton = action.canApprove && action.allowAlways
    ? decisionButton(
        "Luôn cho phép trên máy này",
        "always",
        action.id,
      )
    : "";
  const renderValue = (field) => field.diff
    ? `<pre class="approval-diff">${escapeHtml(field.value)}</pre>`
    : escapeHtml(field.value);
  const fields = action.fields.filter((field) => !field.detail).map((field) =>
    `<div><dt>${escapeHtml(field.label)}</dt><dd>${renderValue(field)}</dd></div>`,
  ).join("");
  const details = action.fields.filter((field) => field.detail).map((field) =>
    `<details class="approval-detail"><summary>${escapeHtml(field.label)}</summary>${renderValue(field)}</details>`,
  ).join("");
  return `
    <article class="card approval-card" data-approval-card="${escapeHtml(action.id)}">
      <h3>${escapeHtml(action.title)}</h3>
      <p>${escapeHtml(action.description)}</p>
      <div class="approval-impact${action.destructive ? " approval-impact-destructive" : ""}">
        <strong>Tác động</strong>
        <p>${escapeHtml(action.impact)}</p>
      </div>
      ${fields ? `<dl class="approval-fields">${fields}</dl>` : ""}
      ${details}
      ${action.context ? `<p class="approval-target">${escapeHtml(action.context)}</p>` : ""}
      <div class="approval-actions">
        ${allowOnceButton}
        ${alwaysButton}
        ${decisionButton("Từ chối", "reject", action.id)}
      </div>
    </article>
  `;
}

export function renderApprovalMarkup(items) {
  const actions = (Array.isArray(items) ? items : [])
    .map(normalizedAction)
    .filter(Boolean);
  return actions.length
    ? actions.map(approvalCard).join("")
    : '<div class="empty approval-empty">Không có hành động nào đang chờ bạn duyệt.</div>';
}

export function approvalDecisionFromEvent(event, container) {
  const button = event?.target?.closest?.(
    "button[data-approval-decision][data-approval-id]",
  );
  if (!button || container?.contains?.(button) !== true) return null;
  const decision = button.dataset?.approvalDecision;
  const actionId = String(button.dataset?.approvalId ?? "").trim();
  if (!DECISIONS.has(decision) || !actionId) return null;
  return Object.freeze({ actionId, decision });
}

export function createApprovalPresenter(container, { onDecision } = {}) {
  if (
    !container ||
    typeof container.addEventListener !== "function" ||
    typeof container.removeEventListener !== "function"
  ) {
    throw new TypeError("Approval presenter cần một container DOM hợp lệ.");
  }
  if (typeof onDecision !== "function") {
    throw new TypeError("Approval presenter cần callback onDecision.");
  }

  let active = true;
  const handleClick = (event) => {
    if (!active) return;
    const selection = approvalDecisionFromEvent(event, container);
    if (selection !== null) onDecision(selection);
  };
  container.addEventListener("click", handleClick);

  return Object.freeze({
    render(items) {
      container.innerHTML = renderApprovalMarkup(items);
    },
    destroy() {
      if (!active) return;
      active = false;
      container.removeEventListener("click", handleClick);
    },
  });
}
