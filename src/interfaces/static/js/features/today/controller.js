import { createTodayCockpitView } from "./view.js";
import { loadTodayCockpitContext } from "./requests.js";
import {
  browserTimezone,
  buildTodayCockpitSnapshot,
  localDateKey,
} from "./snapshot.js";

export function createTodayCockpitController({
  loadContext = loadTodayCockpitContext,
  onFailure = () => {},
  view = createTodayCockpitView(),
} = {}) {
  let initialized = false;
  let mountElement = null;
  let openPanel = () => false;
  let selectedTodoId = null;
  let loadRevision = 0;
  let context = { activity: null, projects: [] };
  let values = { calendar: [], focus: null, todos: [], todosLoaded: false };

  function snapshot(now = Date.now()) {
    return buildTodayCockpitSnapshot(
      {
        activity: context.activity,
        calendar: values.calendar,
        focus: values.focus,
        projects: context.projects,
        selectedTodoId,
        todos: values.todos,
      },
      { now, timezone: browserTimezone() },
    );
  }

  function render(now = Date.now()) {
    const next = snapshot(now);
    if (selectedTodoId !== null && next.selectedTodo === null) {
      selectedTodoId = null;
      return view.render(snapshot(now), now, {
        dataReady: values.todosLoaded,
      });
    }
    view.render(next, now, { dataReady: values.todosLoaded });
    return next;
  }

  function updateValues(nextValues = {}) {
    for (const key of ["calendar", "todos"]) {
      if (Array.isArray(nextValues[key])) {
        values[key] = nextValues[key];
        if (key === "todos") values.todosLoaded = true;
      }
    }
    if (Object.prototype.hasOwnProperty.call(nextValues, "focus")) {
      values.focus = nextValues.focus;
    }
  }

  function handleClick(event) {
    const button = event.target?.closest?.("button[data-open-panel]");
    if (!button || !mountElement?.contains(button)) return;
    openPanel(button.dataset.openPanel, { focus: true });
  }

  function handleChange(event) {
    if (event.target?.id !== "todayPriorityTodo") return;
    const parsed = Number(event.target.value);
    selectedTodoId = Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
    render();
  }

  function initialize({ mountElement: requestedMount, onOpenPanel } = {}) {
    if (initialized) return false;
    mountElement = requestedMount;
    openPanel = typeof onOpenPanel === "function" ? onOpenPanel : () => false;
    mountElement.addEventListener("click", handleClick);
    mountElement.addEventListener("change", handleChange);
    initialized = true;
    render();
    return true;
  }

  async function loadCockpitData(now) {
    const revision = ++loadRevision;
    view.setLoading();
    try {
      const timezone = browserTimezone();
      const result = await loadContext({
        localDate: localDateKey(now, timezone),
        timezone,
      });
      if (!initialized || revision !== loadRevision) return null;
      if (result.projects?.failed !== true) {
        context.projects = Array.isArray(result.projects?.projects)
          ? result.projects.projects
          : [];
      }
      if (result.activity?.failed !== true) {
        context.activity = result.activity?.review ?? null;
      }
      const refreshed = render(now);
      view.setReady({
        activityAvailable: result.activity?.available === true,
        activityFailed: result.activity?.failed === true,
        projectsAvailable: result.projects?.available === true,
        projectsFailed: result.projects?.failed === true,
      });
      return refreshed;
    } catch (error) {
      if (initialized && revision === loadRevision) {
        view.setReady({ activityFailed: true, projectsFailed: true });
        onFailure(error);
      }
      return null;
    }
  }

  function refresh({
    issue = false,
    loadCockpit = false,
    now = Date.now(),
    values: nextValues,
  } = {}) {
    if (!initialized) throw new Error("Today Cockpit is not initialized.");
    if (nextValues !== undefined) updateValues(nextValues);
    const current = render(now);
    if (issue) view.setRefreshIssue();
    return loadCockpit ? loadCockpitData(now) : current;
  }

  function destroy() {
    if (!initialized) return false;
    loadRevision += 1;
    mountElement.removeEventListener("click", handleClick);
    mountElement.removeEventListener("change", handleChange);
    mountElement = null;
    openPanel = () => false;
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize, refresh, snapshot });
}
