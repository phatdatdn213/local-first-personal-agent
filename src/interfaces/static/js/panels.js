import { api } from "./api.js";
import {
  renderCalendarEvents,
  renderMemories,
  renderNotes,
  renderProfile,
  renderScheduledTasks,
} from "./panel-view.js";
import { resourceCommand } from "./resource-actions.js";
import { element } from "./ui.js";

const RESOURCE_LIST_IDS = [
  "calendar-list",
  "scheduled-list",
  "memories-list",
  "notes-list",
];

const PANEL_LOADERS = Object.freeze([
  ["calendar", "/calendar?days_ahead=14"],
  ["scheduled", "/scheduled"],
  ["memories", "/memories"],
  ["notes", "/notes"],
  ["profile", "/profile"],
]);

const PANEL_STATUS = Object.freeze({
  calendar: ["calendarLoadStatus", "Lịch"],
  scheduled: ["calendarLoadStatus", "Nhắc & tự động"],
  memories: ["memoriesLoadStatus", "Ký ức"],
  notes: ["notesLoadStatus", "Ghi chú"],
  profile: ["profileLoadStatus", "Hồ sơ"],
});

let queueCommand = async () => {};
let actionsInitialized = false;

async function handleResourceAction(event) {
  const container = event.currentTarget;
  const button = event.target?.closest?.("button[data-resource-action]");
  if (!button || !container.contains(button)) return;

  const command = resourceCommand(
    button.dataset.resourceAction,
    button.dataset.resourceId,
  );
  if (!command) return;

  button.disabled = true;
  try {
    await queueCommand(command);
  } finally {
    button.disabled = false;
  }
}

export function initializePanels({ onCommand }) {
  queueCommand = typeof onCommand === "function" ? onCommand : async () => {};
  if (actionsInitialized) return;
  actionsInitialized = true;
  for (const id of RESOURCE_LIST_IDS) {
    element(id).addEventListener("click", (event) => {
      void handleResourceAction(event);
    });
  }
}

export async function fetchDashboardPanels() {
  const settled = await Promise.allSettled(
    PANEL_LOADERS.map(([, path]) => api(path)),
  );
  return Object.freeze(
    Object.fromEntries(
      PANEL_LOADERS.map(([name], index) => [name, settled[index]]),
    ),
  );
}

export function applyDashboardPanels(results) {
  const renderers = {
    calendar: () =>
      renderCalendarEvents(
        element("calendar-list"),
        results.calendar.value,
      ),
    scheduled: () =>
      renderScheduledTasks(
        element("scheduled-list"),
        results.scheduled.value,
      ),
    memories: () =>
      renderMemories(element("memories-list"), results.memories.value),
    notes: () => renderNotes(element("notes-list"), results.notes.value),
    profile: () =>
      renderProfile(element("profile-content"), results.profile.value),
  };
  const values = {};
  const failures = [];
  const failedLabelsByStatus = new Map();
  for (const [name] of PANEL_LOADERS) {
    const result = results?.[name];
    if (result?.status === "fulfilled") {
      renderers[name]();
      values[name] = result.value;
    } else {
      failures.push(result?.reason || new Error(`${name} chưa tải được.`));
      const [statusId, label] = PANEL_STATUS[name];
      const labels = failedLabelsByStatus.get(statusId) || [];
      labels.push(label);
      failedLabelsByStatus.set(statusId, labels);
    }
  }
  for (const statusId of new Set(
    Object.values(PANEL_STATUS).map(([id]) => id),
  )) {
    const labels = failedLabelsByStatus.get(statusId) || [];
    element(statusId).textContent = labels.length
      ? `${labels.join(", ")} chưa cập nhật; dữ liệu cũ vẫn được giữ.`
      : "";
  }
  return Object.freeze({ failures, values: Object.freeze(values) });
}

export async function loadDashboardPanels() {
  return applyDashboardPanels(await fetchDashboardPanels());
}
