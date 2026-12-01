import {
  fetchInboxPage,
  fetchInboxProjects,
  fetchInboxSchema,
  stageInboxAction,
} from "./features/inbox/requests.js";
import {
  hideInboxEmptyState,
  renderInboxPage,
  setInboxPermissions,
} from "./inbox-view.js?v=20260901-ux-refresh-1";
import {
  currentAccessCapabilities,
  dashboardRequestAllowed,
} from "./access-capabilities.js?v=20260916-todo-preview-1";
import { hasDirtyOrFocusedInput } from "./refresh-guard.js";
import { rememberActiveSession } from "./session.js";
import { element } from "./ui.js";

const PAGE_SIZE = 25;
const INBOX_DRAFT_SELECTOR = [
  "#inboxCaptureForm input",
  "#inboxCaptureForm textarea",
  "#inboxCaptureForm select",
  "#inboxList input",
  "#inboxList textarea",
  "#inboxList select",
].join(", ");

const DEFAULT_REQUESTS = Object.freeze({
  fetchPage: fetchInboxPage,
  fetchProjects: fetchInboxProjects,
  fetchSchema: fetchInboxSchema,
  stageAction: stageInboxAction,
});

function remotePayloadAllowed(payload, permissions) {
  const action = payload?.action;
  if (action === "capture_inbox_item") return payload.input_type === "text";
  if (["review_inbox_item", "archive_inbox_item"].includes(action)) {
    return permissions.triageEnabled;
  }
  if (action === "convert_inbox_to_todo") return permissions.todoEnabled;
  if (action === "convert_inbox_to_note") return permissions.noteEnabled;
  return permissions.projectEnabled && action === "link_inbox_to_project";
}

export function hasInboxDraft(
  container = element("inbox"),
  activeElement = globalThis.document?.activeElement ?? null,
) {
  return hasDirtyOrFocusedInput(container, {
    activeElement,
    selector: INBOX_DRAFT_SELECTOR,
  });
}

export function createInboxController({
  approvalPort,
  onFailure = () => {},
  requests = DEFAULT_REQUESTS,
} = {}) {
  if (typeof approvalPort?.render !== "function") {
    throw new TypeError("Inbox cần platform approval port.");
  }
  let offset = 0;
  let hasMore = false;
  let loading = false;
  let initialized = false;
  const cleanupCallbacks = [];

  function permissions() {
    const capabilities = currentAccessCapabilities();
    return Object.freeze({
      readEnabled:
        dashboardRequestAllowed("/inbox/schema-status") &&
        dashboardRequestAllowed("/inbox") &&
        dashboardRequestAllowed("/inbox/1"),
      captureEnabled:
        dashboardRequestAllowed("/inbox/actions", { method: "POST" }) &&
        (!capabilities || capabilities.remoteWriteCapabilities?.inboxCapture === true),
      remoteInbox: capabilities?.remoteWriteCapabilities?.inboxCapture === true,
      triageEnabled: capabilities?.remoteWriteCapabilities?.inboxTriage === true,
      todoEnabled: capabilities?.remoteWriteCapabilities?.inboxToTodo === true,
      noteEnabled: capabilities?.remoteWriteCapabilities?.inboxToNote === true,
      projectEnabled: capabilities?.remoteWriteCapabilities?.inboxToProject === true,
    });
  }

  function setStatus(message, kind = "") {
    const status = element("inboxStatus");
    status.textContent = String(message || "");
    status.dataset.kind = kind;
  }

  function listen(target, eventName, callback) {
    target.addEventListener(eventName, callback);
    cleanupCallbacks.push(() => target.removeEventListener(eventName, callback));
  }

  async function stageAction(payload) {
    if (loading) return false;
    const currentPermissions = permissions();
    if (
      !currentPermissions.captureEnabled ||
      (currentPermissions.remoteInbox && !remotePayloadAllowed(payload, currentPermissions))
    ) {
      setStatus("Quyền hiện tại không cho phép thao tác này. Dữ liệu chưa bị thay đổi.", "error");
      return false;
    }
    loading = true;
    setStatus("Đang chuẩn bị bản xem trước; dữ liệu chưa bị thay đổi…");
    try {
      const data = await requests.stageAction(payload);
      rememberActiveSession(data.session_id, "local_assistant");
      approvalPort.captureSource?.("inbox", document.activeElement);
      approvalPort.render([data.pending_approval]);
      approvalPort.trackStatus?.(data.pending_approval.id, element("inboxStatus"));
      setStatus(
        "Bản xem trước nằm trong Cần quyết định.",
        "success",
      );
      return true;
    } catch (error) {
      setStatus("Không thể chuẩn bị bản xem trước. Dữ liệu chưa bị thay đổi; hãy tải lại rồi thử lại.", "error");
      onFailure(error);
      return false;
    } finally {
      loading = false;
    }
  }

  async function refresh({ background = false } = {}) {
    if (!initialized) throw new Error("Inbox controller is not initialized.");
    if (loading && background) return false;
    if (background && hasInboxDraft()) {
      setStatus(
        "Đang giữ bản nháp; đã hoãn làm mới nền.",
        "warning",
      );
      return true;
    }
    try {
      const currentPermissions = permissions();
      if (!currentPermissions.readEnabled) {
        setInboxPermissions(currentPermissions);
        setStatus("Quyền hiện tại không cho phép đọc Hộp nhận trên máy.", "warning");
        return false;
      }
      const schema = await requests.fetchSchema();
      if (!schema.ready) {
        hideInboxEmptyState();
        setInboxPermissions({ ...currentPermissions, captureEnabled: false });
        element("inboxList").textContent =
          "Hộp nhận trên máy chưa sẵn sàng.";
        setStatus(
          "Dữ liệu chưa bị thay đổi. Hãy hoàn tất bước chuẩn bị dữ liệu trên Mac trước khi thử lại.",
          "warning",
        );
        return false;
      }
      setInboxPermissions(currentPermissions);
      const state = element("inboxStateFilter").value;
      const page = await requests.fetchPage({
        limit: PAGE_SIZE,
        offset,
        state,
      });
      const projectPage = currentPermissions.remoteInbox && !currentPermissions.projectEnabled
        ? { items: [] }
        : await requests.fetchProjects().catch(() => ({ items: [] }));
      const projects = (projectPage.items || []).filter((item) =>
        ["active", "paused"].includes(item.status),
      );
      hasMore = renderInboxPage(
        page,
        projects,
        (payload) => void stageAction(payload),
        {
          guidedEmpty: state === "" && currentPermissions.captureEnabled,
          remoteInbox: currentPermissions.remoteInbox,
          triageEnabled: currentPermissions.triageEnabled,
          todoEnabled: currentPermissions.todoEnabled,
          noteEnabled: currentPermissions.noteEnabled,
          projectEnabled: currentPermissions.projectEnabled,
        },
      ).hasMore;
      setStatus(
        currentPermissions.captureEnabled
          ? ""
          : "Hộp nhận đã tải ở chế độ chỉ xem. Bạn có thể đọc và làm mới; tạo mới đang bị khóa.",
        currentPermissions.captureEnabled ? "success" : "warning",
      );
      return true;
    } catch (error) {
      hideInboxEmptyState();
      setStatus("Không thể tải Hộp nhận. Dữ liệu chưa bị thay đổi; hãy kiểm tra kết nối rồi thử lại.", "error");
      onFailure(error);
      return false;
    }
  }

  function handleCaptureSubmit(event) {
    event.preventDefault();
    void stageAction({
      action: "capture_inbox_item",
      input_type: permissions().remoteInbox ? "text" : element("inboxInputType").value,
      content: element("inboxCaptureContent").value,
    });
  }

  function initialize() {
    if (initialized) return false;
    listen(element("inboxCaptureForm"), "submit", handleCaptureSubmit);
    listen(element("refreshInboxButton"), "click", () => void refresh());
    listen(element("inboxStateFilter"), "change", () => {
      offset = 0;
      void refresh();
    });
    listen(element("inboxPreviousButton"), "click", () => {
      offset = Math.max(0, offset - PAGE_SIZE);
      void refresh();
    });
    listen(element("inboxNextButton"), "click", () => {
      if (!hasMore) return;
      offset += PAGE_SIZE;
      void refresh();
    });
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    while (cleanupCallbacks.length) cleanupCallbacks.pop()();
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize, refresh, stageAction });
}
