import {
  fetchCalendarEvents,
  fetchMemories,
  fetchNotes,
  fetchVaultHealth,
  fetchProfile,
  fetchScheduledTasks,
  stageCalendarAction,
} from "./features/resources/requests.js?v=20260902-hybrid-storage-1";
import { createPanelLoader } from "./panel-loader.js";
import {
  renderCalendarEvents,
  renderMemories,
  renderNotes,
  renderVaultHealth,
  renderProfile,
  renderScheduledTasks,
} from "./panel-view.js?v=20260902-hybrid-storage-1";
import { resourceCommand } from "./resource-actions.js";
import { element } from "./ui.js";
import { api } from "./api.js?v=20260902-hybrid-storage-1";
import { currentAccessCapabilities, dashboardRequestAllowed } from "./access-capabilities.js?v=20260831-phase26-release-1";

const DEFAULT_REQUESTS = Object.freeze({
  calendar: fetchCalendarEvents,
  memories: fetchMemories,
  notes: fetchNotes,
  vault_health: fetchVaultHealth,
  profile: fetchProfile,
  scheduled: fetchScheduledTasks,
});

const DEFAULT_PRESENTERS = Object.freeze({
  calendar: renderCalendarEvents,
  memories: renderMemories,
  notes: renderNotes,
  vault_health: renderVaultHealth,
  profile: renderProfile,
  scheduled: renderScheduledTasks,
});

const DISABLED_RESOURCE = Object.freeze({ disabled: true });

function resolveOption(value) {
  return typeof value === "function" ? value() : value;
}

function setPanelStatus(status, message, kind = "") {
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

function handleResourceAction(event, mountElement, onCommand, onResourceAction) {
  const button = event.target?.closest?.("button[data-resource-action]");
  if (!button || !mountElement.contains(button)) return;
  if (typeof onResourceAction === "function" && onResourceAction(button) === true) return;
  const command = resourceCommand(
    button.dataset.resourceAction,
    button.dataset.resourceId,
  );
  if (!command) return;

  button.disabled = true;
  Promise.resolve(onCommand(command)).finally(() => {
    button.disabled = false;
  });
}

export function createResourcePanelController({
  elementById = element,
  mountId,
  onCommand = async () => {},
  onResourceAction = null,
  onFailure = () => {},
  resources,
  statusId,
  successMessage,
} = {}) {
  if (!mountId || !statusId) {
    throw new TypeError("Resource panel requires mount/status IDs.");
  }
  const loader = createPanelLoader({ resources });
  let initialized = false;
  let mountElement = null;
  let refreshPromise = null;

  function onClick(event) {
    handleResourceAction(event, mountElement, onCommand, onResourceAction);
  }

  function initialize({ mountElement: requestedMount = null } = {}) {
    if (initialized) return false;
    mountElement = requestedMount || elementById(mountId);
    mountElement.addEventListener("click", onClick);
    initialized = true;
    return true;
  }

  async function performRefresh({ background = false } = {}) {
    const status = elementById(statusId);
    if (!background) setPanelStatus(status, "Đang tải dữ liệu local…");
    status.setAttribute("aria-busy", "true");
    try {
      const outcome = await loader.load();
      if (outcome.failures.length) {
        const labels = outcome.failures.map((failure) => failure.label);
        setPanelStatus(
          status,
          `${labels.join(", ")} chưa cập nhật; dữ liệu cũ vẫn được giữ.`,
          "warning",
        );
        for (const failure of outcome.failures) onFailure(failure.error);
      } else {
        setPanelStatus(status, successMessage, "success");
      }
      return outcome;
    } finally {
      status.removeAttribute("aria-busy");
    }
  }

  function refresh(options = {}) {
    if (!initialized) {
      throw new Error(`${mountId} panel controller is not initialized.`);
    }
    if (refreshPromise) return refreshPromise;
    refreshPromise = performRefresh(options).finally(() => {
      refreshPromise = null;
    });
    return refreshPromise;
  }

  function destroy() {
    if (!initialized) return false;
    mountElement.removeEventListener("click", onClick);
    mountElement = null;
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize, refresh });
}

function resourceOptions(options, definitions) {
  const elementById = options.elementById || element;
  const requests = options.requests || DEFAULT_REQUESTS;
  const presenters = options.presenters || DEFAULT_PRESENTERS;
  return {
    ...options,
    elementById,
    resources: definitions.map((definition) => ({
      label: definition.label,
      name: definition.name,
      present(value) {
        if (value === DISABLED_RESOURCE) return;
        presenters[definition.name](
          elementById(definition.targetId),
          value,
          resolveOption(definition.mutable),
        );
      },
      request() {
        if (resolveOption(definition.enabled ?? true) !== true) {
          return Promise.resolve(DISABLED_RESOURCE);
        }
        return requests[definition.name]();
      },
    })),
  };
}

export function createCalendarPanelController(options = {}) {
  const elementById = options.elementById || element;
  const remoteWrite = () =>
    currentAccessCapabilities()?.remoteWriteCapabilities?.calendarLocal === true &&
    dashboardRequestAllowed("/calendar/actions", { method: "POST" });
  const readOnly = () => options.readOnly ?? (
    !remoteWrite() && !dashboardRequestAllowed("/chat", { method: "POST" })
  );
  const scheduledAllowed = () =>
    (remoteWrite() || !readOnly()) && dashboardRequestAllowed("/scheduled");
  const approvalPort = options.approvalPort;
  const stage = options.stageCalendarAction || stageCalendarAction;
  const rememberSession = options.rememberActiveSession || (() => {});
  const calendarTimestamp = (value) => value ? new Date(value).toISOString() : null;
  async function stagePreview(payload, source) {
    try {
      const data = await stage(payload);
      rememberSession(data.session_id, "local_assistant");
      approvalPort?.captureSource?.("calendar", source);
      approvalPort?.render?.([data.pending_approval]);
      elementById("remoteCalendarStatus").textContent =
        "Preview đã vào mục Hành động; lịch chưa thay đổi.";
    } catch (error) {
      elementById("remoteCalendarStatus").textContent = `Không thể tạo preview: ${error.message}`;
    }
  }
  const controller = createResourcePanelController({
    ...resourceOptions(options, [
      {
        label: "Lịch",
        name: "calendar",
        targetId: "calendar-list",
        mutable: () => remoteWrite() ? "remote" : !readOnly(),
      },
      {
        label: "Nhắc & tự động",
        name: "scheduled",
        targetId: "scheduled-list",
        enabled: scheduledAllowed,
        mutable: () => !remoteWrite(),
      },
    ]),
    onResourceAction(button) {
      if (!remoteWrite() || !["update_local_calendar_event", "delete_local_calendar_event"].includes(button.dataset.resourceAction)) return false;
      const payload = {
        action: button.dataset.resourceAction,
        event_id: Number(button.dataset.resourceId),
      };
      if (payload.action === "update_local_calendar_event") {
        const card = button.closest("article");
        for (const field of ["title", "start_at"]) {
          const value = card.querySelector(`[data-calendar-edit="${field}"]`).value;
          payload[field] = field === "start_at" ? calendarTimestamp(value) : value;
        }
      }
      void stagePreview(payload, button);
      return true;
    },
    mountId: "calendar",
    statusId: "calendarLoadStatus",
    successMessage: "Lịch/nhắc local đã cập nhật.",
  });
  const baseInitialize = controller.initialize;
  const baseRefresh = controller.refresh;
  const baseDestroy = controller.destroy;
  let form = null;
  let formListening = false;
  const onSubmit = (event) => {
    event.preventDefault();
    void stagePreview({
      action: "create_local_calendar_event",
      title: elementById("remoteCalendarTitle").value,
      start_at: calendarTimestamp(elementById("remoteCalendarStart").value),
      end_at: calendarTimestamp(elementById("remoteCalendarEnd").value),
      description: elementById("remoteCalendarDescription").value,
      location: elementById("remoteCalendarLocation").value,
    }, event.submitter);
  };
  return Object.freeze({
    ...controller,
    initialize(value) {
      const result = baseInitialize(value);
      return result;
    },
    refresh(value) {
      const enabled = remoteWrite();
      if (enabled && !form) form = elementById("remoteCalendarCreateForm");
      if (form) form.hidden = !enabled;
      if (enabled && !formListening) {
        form.addEventListener("submit", onSubmit);
        formListening = true;
      } else if (!enabled && formListening) {
        form.removeEventListener("submit", onSubmit);
        formListening = false;
      }
      return baseRefresh(value);
    },
    destroy() {
      if (formListening) form?.removeEventListener("submit", onSubmit);
      formListening = false;
      form = null;
      return baseDestroy();
    },
  });
}

export function createMemoriesPanelController(options = {}) {
  const enabled = dashboardRequestAllowed("/memories");
  return createResourcePanelController({
    ...resourceOptions(options, [
      { label: "Ký ức", name: "memories", targetId: "memories-list", enabled },
    ]),
    mountId: "memories",
    statusId: "memoriesLoadStatus",
    successMessage: "Ký ức local đã được cập nhật.",
  });
}

export function createNotesPanelController(options = {}) {
  const readOnly = options.readOnly ?? !dashboardRequestAllowed("/chat", { method: "POST" });
  const apiRequest = options.apiRequest || api;
  const approvalPort = options.approvalPort;
  const rememberSession = options.rememberActiveSession || (() => {});
  const onResourceAction = (button) => {
    if (button.dataset.resourceAction !== "review_note_metadata") return false;
    button.disabled = true;
    void apiRequest("/notes/actions", {
      method: "POST",
      body: JSON.stringify({
        action: "review_metadata",
        slug: button.dataset.resourceSlug,
        fingerprint: button.dataset.resourceFingerprint,
      }),
    }).then((data) => {
      rememberSession(data.session_id, "local_assistant");
      approvalPort?.render?.([data.pending_approval], { focus: true });
    }).catch(options.onFailure || (() => {})).finally(() => {
      button.disabled = false;
    });
    return true;
  };
  return createResourcePanelController({
    ...resourceOptions(options, [
      { label: "Trạng thái kho", name: "vault_health", targetId: "notes-vault-health", mutable: false },
      { label: "Ghi chú", name: "notes", targetId: "notes-list", mutable: !readOnly },
    ]),
    mountId: "notes",
    onResourceAction,
    statusId: "notesLoadStatus",
    successMessage: "Ghi chú local đã được cập nhật.",
  });
}

export function createProfilePanelController(options = {}) {
  const enabled = dashboardRequestAllowed("/profile");
  return createResourcePanelController({
    ...resourceOptions(options, [
      { label: "Hồ sơ", name: "profile", targetId: "profile-content", enabled },
    ]),
    mountId: "profile",
    statusId: "profileLoadStatus",
    successMessage: "Hồ sơ local đã được cập nhật.",
  });
}
