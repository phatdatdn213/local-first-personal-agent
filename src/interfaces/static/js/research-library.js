import { api } from "./api.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260916-todo-preview-1";
import {
  closeResearchDetail,
  renderResearchDetail,
  renderResearchList,
  setResearchBusy,
  setResearchStatus,
} from "./research-library-view.js";
import { element } from "./ui.js";

let currentItems = [];
let selectedId = null;
let listRevision = 0;
let detailRevision = 0;
let queueCommand = async () => {};
let openPanel = () => false;
let failureHandler = () => {};
let initialized = false;

function displayId(value) {
  const normalized = Number(value);
  return Number.isSafeInteger(normalized) && normalized !== 0 ? normalized : null;
}

function currentQuery() {
  return element("researchSearchInput").value.trim();
}

function handleFailure(error, fallbackMessage) {
  setResearchStatus(error?.message || fallbackMessage, "error");
  failureHandler(error);
}

export async function refreshResearchLibrary({ background = false } = {}) {
  const revision = ++listRevision;
  const searchRequest = { method: "POST" };
  if (!dashboardRequestAllowed("/research-notes/search", searchRequest)) {
    detailRevision += 1;
    currentItems = [];
    selectedId = null;
    closeResearchDetail();
    renderResearchList(currentItems);
    setResearchBusy(false);
    setResearchStatus("Quyền truy cập hiện tại chưa mở kho nghiên cứu.");
    return currentItems;
  }
  if (!background) setResearchStatus("Đang tải kho nghiên cứu…");
  setResearchBusy(true);
  try {
    const value = await api("/research-notes/search", {
      ...searchRequest,
      body: JSON.stringify({ query: currentQuery(), limit: 50, offset: 0 }),
    });
    if (revision !== listRevision) return [];
    const mutationsAllowed = dashboardRequestAllowed("/chat", searchRequest);
    currentItems = Array.isArray(value?.items)
      ? value.items.map((note) => ({ ...note, read_only: !mutationsAllowed || Number(note?.id) < 0 }))
      : [];
    if (!currentItems.some((note) => Number(note?.id) === selectedId)) {
      selectedId = null;
      closeResearchDetail();
    }
    renderResearchList(currentItems, selectedId);
    setResearchStatus(
      value?.has_more
        ? `Đang hiển thị ${currentItems.length} kết quả đầu tiên.`
        : `${currentItems.length} ghi chú nghiên cứu.`,
      "success",
    );
    return currentItems;
  } catch (error) {
    if (revision === listRevision) {
      handleFailure(error, "Không thể tải kho nghiên cứu.");
    }
    throw error;
  } finally {
    if (revision === listRevision) setResearchBusy(false);
  }
}

async function showResearchDetail(noteId, sourceButton) {
  const revision = ++detailRevision;
  sourceButton.disabled = true;
  setResearchStatus("Đang đọc ghi chú nghiên cứu…");
  try {
    const value = await api(`/research-notes/${noteId}`);
    if (revision !== detailRevision) return;
    selectedId = noteId;
    renderResearchList(currentItems, selectedId);
    renderResearchDetail(value);
    setResearchStatus("Nội dung được đọc trực tiếp từ vault local.", "success");
  } catch (error) {
    if (revision === detailRevision) {
      handleFailure(error, "Không thể đọc ghi chú nghiên cứu này.");
    }
  } finally {
    sourceButton.disabled = false;
  }
}

async function handleResearchListClick(event) {
  const container = element("researchList");
  const openButton = event.target?.closest?.("button[data-research-note-id]");
  if (openButton && container.contains(openButton)) {
    const noteId = displayId(openButton.dataset.researchNoteId);
    if (noteId !== null) await showResearchDetail(noteId, openButton);
    return;
  }

  const deleteButton = event.target?.closest?.("button[data-research-delete-id]");
  if (!deleteButton || !container.contains(deleteButton)) return;
  const noteId = displayId(deleteButton.dataset.researchDeleteId);
  if (noteId === null) return;
  deleteButton.disabled = true;
  try {
    await queueCommand(`delete_note #${noteId}`);
  } finally {
    deleteButton.disabled = false;
  }
}

export function initializeResearchLibrary({
  onCommand,
  onOpenPanel,
  onFailure,
} = {}) {
  queueCommand = typeof onCommand === "function" ? onCommand : async () => {};
  openPanel = typeof onOpenPanel === "function" ? onOpenPanel : () => false;
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  if (!initialized) {
    initialized = true;
    element("researchSearchForm").addEventListener("submit", (event) => {
      event.preventDefault();
      void refreshResearchLibrary().catch(() => {});
    });
    element("researchRefreshButton").addEventListener("click", () => {
      void refreshResearchLibrary().catch(() => {});
    });
    element("researchList").addEventListener("click", (event) => {
      void handleResearchListClick(event);
    });
    element("researchCloseDetailButton").addEventListener("click", () => {
      selectedId = null;
      closeResearchDetail();
      renderResearchList(currentItems, selectedId);
    });
    element("researchStartChatButton").addEventListener("click", () => {
      openPanel("chat", { focus: true });
    });
  }
  return Object.freeze({ refresh: refreshResearchLibrary });
}
