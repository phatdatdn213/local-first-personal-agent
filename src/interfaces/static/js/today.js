import {
  renderTodayBriefing,
  renderTodayNextEvent,
  renderTodayTodos,
  todayDateLabel,
} from "./today-view.js";
import { element } from "./ui.js";

const snapshot = {
  briefings: [],
  calendar: [],
  todos: [],
};

let openPanel = () => false;
let initialized = false;

function updatedAtLabel(now) {
  return `Cập nhật lúc ${new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(now))}`;
}

export function updateTodayOverview(values = {}, now = Date.now()) {
  for (const key of Object.keys(snapshot)) {
    if (Array.isArray(values[key])) snapshot[key] = values[key];
  }
  element("todayDate").textContent = todayDateLabel(now);
  element("todayTodoList").innerHTML = renderTodayTodos(snapshot.todos);
  element("todayNextEvent").innerHTML = renderTodayNextEvent(
    snapshot.calendar,
    now,
  );
  element("todayBriefing").innerHTML = renderTodayBriefing(
    snapshot.briefings,
    now,
  );
  element("dashboardUpdatedAt").textContent = updatedAtLabel(now);
}

export function markTodayRefreshIssue() {
  element("dashboardUpdatedAt").textContent =
    "Một phần dữ liệu chưa cập nhật — dữ liệu cũ vẫn được giữ.";
}

export function initializeToday({ onOpenPanel } = {}) {
  openPanel =
    typeof onOpenPanel === "function" ? onOpenPanel : () => false;
  if (initialized) return;
  initialized = true;
  element("today").addEventListener("click", (event) => {
    const button = event.target?.closest?.("button[data-open-panel]");
    if (!button || !element("today").contains(button)) return;
    openPanel(button.dataset.openPanel, { focus: true });
  });
  updateTodayOverview();
}
