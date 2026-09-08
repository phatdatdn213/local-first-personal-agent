import { element, formatLocalTime } from "./ui.js";

const STATE_LABELS = Object.freeze({
  staged: "Đã tạo",
  claimed: "Đã nhận",
  waiting_for_user: "Chờ bạn",
  api_ready: "Sẵn sàng API",
  submitting: "Đang xử lý",
  completed: "Hoàn tất",
  failed: "Thất bại",
  needs_review: "Cần xem lại",
});

const WORKFLOW_LABELS = Object.freeze({
  public_research: "Tra cứu nguồn công khai",
  email_draft: "Bản nháp email",
  learning_plan: "Cố vấn học tập",
  language_practice: "Luyện ngoại ngữ",
});

const CHANNEL_LABELS = Object.freeze({
  manual: "Thủ công",
  local: "Trên máy",
  cloud: "Dịch vụ bên ngoài",
});
const EXECUTION_ID_PATTERN = /^[0-9a-f]{32}$/;

function documentRef() {
  return element("handoffReviewList").ownerDocument || document;
}

function textNode(tagName, text, className = "") {
  const node = documentRef().createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

function stateLabel(value) {
  return STATE_LABELS[value] || "Trạng thái không xác định";
}

function workflowLabel(value) {
  return WORKFLOW_LABELS[value] || "Quy trình không xác định";
}

function channelLabel(value) {
  return CHANNEL_LABELS[value] || "Kênh không xác định";
}

function reviewMetadata(value) {
  return [
    workflowLabel(value?.workflow),
    channelLabel(value?.execution_channel),
    formatLocalTime(value?.updated_at),
  ].filter(Boolean);
}

export function setHandoffReviewStatus(message, kind = "info") {
  const status = element("handoffReviewStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function setHandoffReviewBusy(value) {
  const busy = value === true;
  element("handoffReviewList").setAttribute("aria-busy", String(busy));
  element("handoffReviewRefresh").disabled = busy;
  element("handoffReviewState").disabled = busy;
}

export function renderHandoffReviewList(items, selectedId = null) {
  const container = element("handoffReviewList");
  container.replaceChildren();
  const collection = Array.isArray(items) ? items : [];

  for (const item of collection) {
    if (!EXECUTION_ID_PATTERN.test(item?.execution_id || "")) continue;
    const card = documentRef().createElement("article");
    card.className = "handoff-review-item";
    card.dataset.state = String(item.state || "unknown");

    const openButton = textNode(
      "button",
      stateLabel(item.state),
      "handoff-review-open",
    );
    openButton.type = "button";
    openButton.dataset.executionId = item.execution_id;
    openButton.setAttribute("aria-controls", "handoffReviewDetail");
    if (item.execution_id === selectedId) {
      openButton.setAttribute("aria-current", "true");
    }
    card.appendChild(openButton);
    card.appendChild(
      textNode("p", reviewMetadata(item).join(" · "), "meta"),
    );
    if (item.failure_code) {
      card.appendChild(
        textNode(
          "p",
          `Mã lỗi an toàn: ${item.failure_code}`,
          "handoff-review-failure",
        ),
      );
    }
    container.appendChild(card);
  }

  if (!container.children.length) {
    container.appendChild(
      textNode("div", "Không có phiên xử lý phù hợp.", "empty"),
    );
  }
}

export function renderHandoffReviewPagination({
  offset,
  count,
  nextOffset,
}) {
  const safeOffset = Number.isSafeInteger(offset) && offset >= 0 ? offset : 0;
  const safeCount = Number.isSafeInteger(count) && count >= 0 ? count : 0;
  element("handoffReviewPrev").disabled = safeOffset === 0;
  element("handoffReviewNext").disabled = !Number.isSafeInteger(nextOffset);
  element("handoffReviewPage").textContent = safeCount
    ? `Mục ${safeOffset + 1}–${safeOffset + safeCount}`
    : "0 mục";
}

export function renderHandoffReviewDetail(value) {
  const detail = element("handoffReviewDetail");
  detail.replaceChildren();
  detail.dataset.state = String(value?.state || "unknown");

  detail.appendChild(
    textNode("h4", stateLabel(value?.state), "handoff-review-detail-state"),
  );
  detail.appendChild(
    textNode(
      "p",
      `${workflowLabel(value?.workflow)} · ${channelLabel(value?.execution_channel)}`,
      "handoff-review-detail-binding",
    ),
  );
  const technical = documentRef().createElement("details");
  technical.className = "technical-details";
  technical.appendChild(textNode("summary", "Chi tiết kỹ thuật"));
  technical.appendChild(
    textNode(
      "p",
      `Nhà cung cấp: ${value?.provider_id || "không xác định"} · Mô hình: ${value?.model_id || "không xác định"}`,
      "specialist-binding",
    ),
  );
  detail.appendChild(technical);
  if (value?.state === "needs_review") {
    detail.appendChild(
      textNode(
        "p",
        "Cách xử lý: hệ thống không tự thử lại. Hãy đóng bản ghi này và tạo yêu cầu mới nếu vẫn cần kết quả.",
        "handoff-review-outcome",
      ),
    );
  }
  detail.appendChild(
    textNode(
      "p",
      `Tạo: ${formatLocalTime(value?.created_at)} · Cập nhật: ${formatLocalTime(value?.updated_at)}`,
      "meta",
    ),
  );
  detail.appendChild(
    textNode(
      "p",
      value?.failure_code
        ? `Mã lỗi an toàn: ${value.failure_code}`
        : "Mã lỗi an toàn: không có",
      "handoff-review-failure",
    ),
  );
  detail.appendChild(
    textNode(
      "p",
      `Bước ${value?.completed_steps ?? 0}/${value?.total_steps ?? 1} · Lần thử ${value?.attempt_count ?? 0}`,
      "meta",
    ),
  );
  detail.hidden = false;
  element("handoffReviewCloseDetail").hidden = false;
  detail.focus();
}

export function closeHandoffReviewDetail() {
  const detail = element("handoffReviewDetail");
  detail.hidden = true;
  detail.replaceChildren();
  delete detail.dataset.state;
  element("handoffReviewCloseDetail").hidden = true;
}
