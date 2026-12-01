import { api } from "./api.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260916-todo-preview-1";
import {
  closeHandoffReviewDetail,
  renderHandoffReviewDetail,
  renderHandoffReviewList,
  renderHandoffReviewPagination,
  setHandoffReviewBusy,
  setHandoffReviewStatus,
} from "./handoff-review-view.js?v=20260901-ux-refresh-1";
import { element } from "./ui.js";

const PAGE_SIZE = 10;
const MAX_OFFSET = 10_000;
const EXECUTION_ID_PATTERN = /^[0-9a-f]{32}$/;
const STATES = new Set([
  "staged",
  "claimed",
  "waiting_for_user",
  "api_ready",
  "submitting",
  "completed",
  "failed",
  "needs_review",
]);

let currentItems = [];
let currentOffset = 0;
let nextOffset = null;
let selectedId = null;
let listRevision = 0;
let detailRevision = 0;
let failureHandler = () => {};
let initialized = false;

function selectedState() {
  const value = element("handoffReviewState").value;
  return STATES.has(value) ? value : null;
}

function listPath(offset) {
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(offset),
  });
  const state = selectedState();
  if (state) query.set("state", state);
  return `/orchestrator/cloud/executions?${query.toString()}`;
}

function reportFailure(error, fallbackMessage) {
  setHandoffReviewStatus(error?.message || fallbackMessage, "error");
  failureHandler(error);
}

function boundedNextOffset(value) {
  return Number.isSafeInteger(value) && value >= 0 && value <= MAX_OFFSET
    ? value
    : null;
}

export async function refreshHandoffReviewCenter({
  offset = currentOffset,
  background = false,
} = {}) {
  const boundedOffset =
    Number.isSafeInteger(offset) && offset >= 0 && offset <= MAX_OFFSET
      ? offset
      : 0;
  const revision = ++listRevision;
  const path = listPath(boundedOffset);
  if (!dashboardRequestAllowed(path)) {
    detailRevision += 1;
    currentItems = [];
    selectedId = null;
    nextOffset = null;
    currentOffset = 0;
    closeHandoffReviewDetail();
    renderHandoffReviewList([]);
    setHandoffReviewBusy(false);
    renderHandoffReviewPagination({ offset: 0, count: 0, nextOffset });
    setHandoffReviewStatus("Quyền truy cập hiện tại chưa mở lịch sử chuyên môn.");
    return currentItems;
  }
  if (!background) setHandoffReviewStatus("Đang tải lịch sử specialist…");
  setHandoffReviewBusy(true);
  try {
    const value = await api(path);
    if (revision !== listRevision) return [];
    currentItems = Array.isArray(value?.items) ? value.items : [];
    currentOffset = boundedOffset;
    nextOffset = boundedNextOffset(value?.next_offset);
    if (!currentItems.some((item) => item.execution_id === selectedId)) {
      selectedId = null;
      closeHandoffReviewDetail();
    }
    renderHandoffReviewList(currentItems, selectedId);
    renderHandoffReviewPagination({
      offset: currentOffset,
      count: currentItems.length,
      nextOffset,
    });
    setHandoffReviewStatus(
      `${currentItems.length} mục lifecycle chỉ đọc.`,
      "success",
    );
    return currentItems;
  } catch (error) {
    if (revision === listRevision) {
      reportFailure(error, "Không thể tải lịch sử specialist.");
    }
    throw error;
  } finally {
    if (revision === listRevision) setHandoffReviewBusy(false);
  }
}

async function showDetail(executionId, sourceButton) {
  const revision = ++detailRevision;
  sourceButton.disabled = true;
  setHandoffReviewStatus("Đang tải chi tiết lifecycle…");
  try {
    const value = await api(
      `/orchestrator/cloud/executions/${encodeURIComponent(executionId)}`,
    );
    if (revision !== detailRevision) return;
    selectedId = executionId;
    renderHandoffReviewList(currentItems, selectedId);
    renderHandoffReviewDetail(value);
    setHandoffReviewStatus("Chi tiết chỉ gồm metadata an toàn.", "success");
  } catch (error) {
    if (revision === detailRevision) {
      reportFailure(error, "Không thể tải chi tiết lifecycle.");
    }
  } finally {
    sourceButton.disabled = false;
  }
}

function handleListClick(event) {
  const container = element("handoffReviewList");
  const button = event.target?.closest?.("button[data-execution-id]");
  if (!button || !container.contains(button)) return;
  const executionId = button.dataset.executionId;
  if (!EXECUTION_ID_PATTERN.test(executionId || "")) return;
  void showDetail(executionId, button);
}

function reloadFirstPage() {
  selectedId = null;
  closeHandoffReviewDetail();
  void refreshHandoffReviewCenter({ offset: 0 }).catch(() => {});
}

export function initializeHandoffReviewCenter({ onFailure } = {}) {
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  if (initialized) {
    return Object.freeze({ refresh: refreshHandoffReviewCenter });
  }
  initialized = true;

  element("handoffReviewState").addEventListener("change", reloadFirstPage);
  element("handoffReviewRefresh").addEventListener("click", () => {
    void refreshHandoffReviewCenter().catch(() => {});
  });
  element("handoffReviewPrev").addEventListener("click", () => {
    const offset = Math.max(0, currentOffset - PAGE_SIZE);
    void refreshHandoffReviewCenter({ offset }).catch(() => {});
  });
  element("handoffReviewNext").addEventListener("click", () => {
    if (!Number.isSafeInteger(nextOffset)) return;
    void refreshHandoffReviewCenter({ offset: nextOffset }).catch(() => {});
  });
  element("handoffReviewList").addEventListener("click", handleListClick);
  element("handoffReviewCloseDetail").addEventListener("click", () => {
    selectedId = null;
    closeHandoffReviewDetail();
    renderHandoffReviewList(currentItems, selectedId);
  });

  renderHandoffReviewPagination({
    offset: 0,
    count: 0,
    nextOffset: null,
  });
  void refreshHandoffReviewCenter().catch(() => {});
  return Object.freeze({ refresh: refreshHandoffReviewCenter });
}
