import { element } from "./ui.js";
import {
  appendSafeSourceCard,
  createSafeTextNode,
} from "./knowledge-source-view.js";

const MATCH_LABELS = Object.freeze({
  literal: "Khớp literal",
  semantic: "Khớp semantic trong ký ức",
});

const LANE_LABELS = Object.freeze({
  literal: "Literal",
  semantic_memory: "Semantic memory",
});

const LANE_STATUS_LABELS = Object.freeze({
  completed: "hoàn tất",
  failed: "lỗi",
  not_requested: "không chạy",
});

export function setKnowledgeSearchStatus(message, kind = "info") {
  const status = element("knowledgeSearchStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function setKnowledgeSearchBusy(value) {
  const busy = value === true;
  element("knowledgeSearchResults").setAttribute("aria-busy", String(busy));
  element("knowledgeSearchButton").disabled = busy;
  element("knowledgeSearchQuery").disabled = busy;
  element("knowledgeSearchMode").disabled = busy;
}

export function renderKnowledgeSearchLanes(lanes) {
  const container = element("knowledgeSearchLanes");
  container.replaceChildren();
  const values = lanes && typeof lanes === "object" ? lanes : {};
  for (const laneName of ["literal", "semantic_memory"]) {
    const lane = values[laneName] || {};
    const status = LANE_STATUS_LABELS[lane.status] || "không xác định";
    const count = Number.isSafeInteger(lane.result_count)
      ? lane.result_count
      : 0;
    const details = [`${LANE_LABELS[laneName]}: ${status}`, `${count} kết quả`];
    if (typeof lane.error_code === "string" && lane.error_code) {
      details.push(`mã lỗi: ${lane.error_code}`);
    }
    container.appendChild(
      createSafeTextNode(container, "span", details.join(" · "), "meta"),
    );
  }
}

export function renderKnowledgeSearchResults(items) {
  const container = element("knowledgeSearchResults");
  container.replaceChildren();
  const values = Array.isArray(items) ? items : [];
  for (const item of values) {
    appendSafeSourceCard(container, {
      body: item?.excerpt || "",
      kicker: `${item?.source_label || "Nguồn local"} · ${MATCH_LABELS[item?.match_type] || "Khớp"}`,
      reference: item?.reference || "",
      title: item?.title || "Kết quả local",
    });
  }
  if (!container.children.length) {
    container.appendChild(
      createSafeTextNode(
        container,
        "div",
        "Không tìm thấy nội dung phù hợp.",
        "empty",
      ),
    );
  }
  return values.length;
}
