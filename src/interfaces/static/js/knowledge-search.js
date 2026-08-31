import { api } from "./api.js";
import {
  renderKnowledgeSearchLanes,
  renderKnowledgeSearchResults,
  setKnowledgeSearchBusy,
  setKnowledgeSearchStatus,
} from "./knowledge-search-view.js";
import { element } from "./ui.js";

let failureHandler = () => {};
let requestRevision = 0;
let initialized = false;

function searchRequest() {
  return {
    query: element("knowledgeSearchQuery").value.trim(),
    mode: element("knowledgeSearchMode").value,
    max_results: 20,
  };
}

export async function runKnowledgeSearch() {
  const request = searchRequest();
  if (!request.query) {
    setKnowledgeSearchStatus("Hãy nhập nội dung cần tìm.", "error");
    return null;
  }
  const revision = ++requestRevision;
  setKnowledgeSearchBusy(true);
  setKnowledgeSearchStatus("Đang tìm trong phạm vi local đã cho phép…");
  try {
    const value = await api("/knowledge-search", {
      method: "POST",
      body: JSON.stringify(request),
    });
    if (revision !== requestRevision) return null;
    renderKnowledgeSearchLanes(value?.lanes);
    const count = renderKnowledgeSearchResults(value?.items);
    if (value?.status === "failed") {
      setKnowledgeSearchStatus(
        "Lane được yêu cầu đã lỗi; hệ thống không tự chuyển sang lane khác.",
        "error",
      );
    } else if (value?.status === "partial") {
      setKnowledgeSearchStatus(
        `Có ${count} kết quả; một lane đã lỗi và được báo riêng.`,
        "warning",
      );
    } else {
      setKnowledgeSearchStatus(
        `${count} kết quả local${value?.truncated ? " trong giới hạn hiện tại" : ""}.`,
        "success",
      );
    }
    return value;
  } catch (error) {
    if (revision === requestRevision) {
      setKnowledgeSearchStatus(
        error?.message || "Không thể hoàn tất tìm kiếm local.",
        "error",
      );
      failureHandler(error);
    }
    throw error;
  } finally {
    if (revision === requestRevision) setKnowledgeSearchBusy(false);
  }
}

export function initializeKnowledgeSearch({ onFailure } = {}) {
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  if (!initialized) {
    initialized = true;
    element("knowledgeSearchForm").addEventListener("submit", (event) => {
      event.preventDefault();
      void runKnowledgeSearch().catch(() => {});
    });
  }
  return Object.freeze({ run: runKnowledgeSearch });
}
