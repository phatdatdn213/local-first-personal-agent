import {
  fetchCalendarEvents,
  fetchMemories,
  fetchNote,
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
} from "./panel-view.js?v=20260916-todo-preview-1";
import { resourceCommand } from "./resource-actions.js";
import { hasDirtyOrFocusedInput } from "./refresh-guard.js";
import { element } from "./ui.js";
import { api } from "./api.js?v=20260916-todo-preview-1";
import { currentAccessCapabilities, dashboardRequestAllowed } from "./access-capabilities.js?v=20260916-todo-preview-1";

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
  disabledMessage = "Quyền truy cập hiện tại chưa mở mục này.",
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
      } else if (Object.values(outcome.values).every((value) => value === DISABLED_RESOURCE)) {
        setPanelStatus(status, disabledMessage);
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
        if (value === DISABLED_RESOURCE && !definition.clearWhenDisabled) return;
        presenters[definition.name](
          elementById(definition.targetId),
          value === DISABLED_RESOURCE ? null : value,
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

export function calendarTimestamp(value, zone = Intl.DateTimeFormat().resolvedOptions().timeZone) {
  if (!value) return null;
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) throw new Error("Giờ nhập chưa hợp lệ.");
  const numbers = value.match(/\d+/g).map(Number);
  const wall = Date.UTC(numbers[0], numbers[1] - 1, numbers[2], numbers[3], numbers[4]);
  const formatter = new Intl.DateTimeFormat("en-CA", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const parts = (instant) => Object.fromEntries(formatter.formatToParts(new Date(instant)).map(p => [p.type, p.value]));
  const candidates = new Set();
  for (const sample of [wall - 86400000, wall, wall + 86400000]) {
    const p = parts(sample);
    const offset = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second) - sample;
    const instant = wall - offset;
    const actual = parts(instant);
    if (`${actual.year}-${actual.month}-${actual.day}T${actual.hour}:${actual.minute}` === value) candidates.add(instant);
  }
  if (candidates.size !== 1) throw new Error("Giờ này không tồn tại hoặc bị trùng do đổi giờ mùa hè. Chọn giờ khác.");
  return new Date([...candidates][0]).toISOString();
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
  const timestamp = (value) => calendarTimestamp(value, currentAccessCapabilities()?.runtimeCapabilities?.timezone);
  let previewInFlight = false;
  async function stagePreview(payload, source) {
    if (previewInFlight) return;
    previewInFlight = true;
    if (source) source.disabled = true;
    const status = elementById("remoteCalendarStatus");
    status.textContent = "Đang chuẩn bị bản xem trước…";
    try {
      const data = await stage(payload);
      rememberSession(data.session_id, "local_assistant");
      approvalPort?.captureSource?.("calendar", source);
      approvalPort?.render?.([data.pending_approval]);
      approvalPort?.trackStatus?.(data.pending_approval.id, status);
      status.textContent = "Bản xem trước nằm trong Cần quyết định.";
    } catch (error) {
      status.textContent = `Không thể tạo bản xem trước: ${error.message}`;
    } finally {
      previewInFlight = false;
      if (source) source.disabled = false;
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
      try {
        if (payload.action === "update_local_calendar_event") {
          const card = button.closest("article");
          payload.title = card.querySelector('[data-calendar-edit="title"]').value;
          payload.start_at = timestamp(card.querySelector('[data-calendar-edit="start_at"]').value);
        }
        void stagePreview(payload, button);
      } catch (error) {
        elementById("remoteCalendarStatus").textContent = error.message;
      }
      return true;
    },
    mountId: "calendar",
    statusId: "calendarLoadStatus",
    successMessage: "Đã cập nhật lịch và nhắc việc.",
  });
  const baseInitialize = controller.initialize;
  const baseRefresh = controller.refresh;
  const baseDestroy = controller.destroy;
  let form = null;
  let formListening = false;
  const onSubmit = (event) => {
    event.preventDefault();
    try { void stagePreview({
      action: "create_local_calendar_event",
      title: elementById("remoteCalendarTitle").value,
      start_at: timestamp(elementById("remoteCalendarStart").value),
      end_at: timestamp(elementById("remoteCalendarEnd").value),
      description: elementById("remoteCalendarDescription").value,
      location: elementById("remoteCalendarLocation").value,
    }, event.submitter); } catch (error) {
      elementById("remoteCalendarStatus").textContent = error.message;
    }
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
      if (form) {
        form.hidden = !enabled;
        const disclosure = form.closest?.("details");
        if (disclosure) disclosure.hidden = !enabled;
      }
      const timezoneLabel = elementById("remoteCalendarTimezone");
      if (timezoneLabel) timezoneLabel.textContent = `Giờ nhập và hiển thị: ${currentAccessCapabilities()?.runtimeCapabilities?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone}.`;

      if (enabled && !formListening) {
        form.addEventListener("submit", onSubmit);
        formListening = true;
      } else if (!enabled && formListening) {
        form.removeEventListener("submit", onSubmit);
        formListening = false;
      }
      if (value?.background && enabled && hasDirtyOrFocusedInput(elementById("calendar-list"))) {
        return Promise.resolve(null);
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

function resourceChatAllowed() {
  return dashboardRequestAllowed("/chat", { method: "POST" });
}

export function createMemoriesPanelController(options = {}) {
  const enabled = () => dashboardRequestAllowed("/memories");
  return createResourcePanelController({
    ...resourceOptions(options, [
      {
        label: "Ký ức", name: "memories", targetId: "memories-list", enabled,
        clearWhenDisabled: true,
        mutable: resourceChatAllowed,
      },
    ]),
    mountId: "memories",
    statusId: "memoriesLoadStatus",
    successMessage: "",
    disabledMessage: "Danh sách ký ức chỉ mở khi dùng trợ lý trực tiếp trên Mac.",
  });
}

export function createNotesPanelController(options = {}) {
  const readOnly = () => {
    const profile = currentAccessCapabilities()?.profile;
    return options.readOnly ?? (
      Boolean(profile && profile !== "local_full") || !resourceChatAllowed()
    );
  };
  const apiRequest = options.apiRequest || api;
  const approvalPort = options.approvalPort;
  const rememberSession = options.rememberActiveSession || (() => {});
  const onResourceAction = (button) => {
    if (button.dataset.resourceAction === "delete_note" && readOnly()) return true;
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
      approvalPort?.captureSource?.("notes", button);
      approvalPort?.render?.([data.pending_approval], { focus: true });
    }).catch(options.onFailure || (() => {})).finally(() => {
      button.disabled = false;
    });
    return true;
  };
  const presenters = options.presenters || {
    ...DEFAULT_PRESENTERS,
    notes: (container, items, mutable) => renderNotes(container, items, mutable, fetchNote),
  };
  const controller = createResourcePanelController({
    ...resourceOptions({ ...options, presenters }, [
      { label: "Trạng thái kho", name: "vault_health", targetId: "notes-vault-health", mutable: false },
      { label: "Ghi chú", name: "notes", targetId: "notes-list", mutable: () => !readOnly() },
    ]),
    mountId: "notes",
    onResourceAction,
    statusId: "notesLoadStatus",
    successMessage: "Đã cập nhật danh sách ghi chú.",
  });
  return Object.freeze({
    ...controller,
    destroy() {
      const search = (options.elementById || element)("notesSearch");
      if (search) search.oninput = null;
      return controller.destroy();
    },
  });
}

export function createProfilePanelController(options = {}) {
  const enabled = () => dashboardRequestAllowed("/profile");
  return createResourcePanelController({
    ...resourceOptions(options, [
      { label: "Hồ sơ", name: "profile", targetId: "profile-content", enabled },
    ]),
    mountId: "profile",
    statusId: "profileLoadStatus",
    successMessage: "Hồ sơ local đã được cập nhật.",
  });
}
