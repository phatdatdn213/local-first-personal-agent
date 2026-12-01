import { createTodayCockpitView } from "./view.js";
import { stageSecretarySuggestion } from "./actions.js";
import { loadTodayCockpitContext } from "./requests.js";
import {
  browserTimezone,
  buildTodayCockpitSnapshot,
  localDateKey,
} from "./snapshot.js";

export function createTodayCockpitController({
  loadContext = loadTodayCockpitContext,
  stageSuggestion = stageSecretarySuggestion,
  onProposalStaged = () => {},
  onOpenDecisions = () => {},
  onOpenFocus = null,
  onFailure = () => {},
  view = createTodayCockpitView(),
} = {}) {
  let initialized = false;
  let mountElement = null;
  let openPanel = () => false;
  let selectedTodoId = null;
  let loadRevision = 0;
  let context = {
    activity: null, automation: null, briefing: null, projects: [],
    researchResults: [], suggestions: [], workResults: [],
  };
  let values = { calendar: [], focus: null, todos: [], todosLoaded: false };

  function snapshot(now = Date.now()) {
    return buildTodayCockpitSnapshot(
      {
        activity: context.activity,
        automation: context.automation,
        briefing: context.briefing,
        calendar: values.calendar,
        focus: values.focus,
        projects: context.projects,
        researchResults: context.researchResults,
        suggestions: context.suggestions,
        workResults: context.workResults,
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

  async function handleClick(event) {
    const target = event.target?.closest?.("button") ?? event.target;
    if (target?.id === "todayOpenActionCenter") {
      onOpenDecisions(target);
      return;
    }
    if (target?.dataset?.chooseTodayPriority !== undefined) {
      const select = mountElement.querySelector("#todayPriorityTodo");
      const picker = select?.closest("details");
      if (picker) picker.open = true;
      select?.focus();
      return;
    }
    const suggestionButton = event.target?.closest?.("button[data-secretary-suggestion]");
    if (
      suggestionButton?.dataset?.secretarySuggestion &&
      mountElement?.contains(suggestionButton)
    ) {
      const suggestion = context.suggestions.find(
        (item) => item.id === suggestionButton.dataset.secretarySuggestion,
      );
      if (!suggestion?.proposal) return;
      suggestionButton.disabled = true;
      try {
        await stageSuggestion(suggestion.proposal);
        await onProposalStaged();
        suggestionButton.textContent = "Đang chờ quyết định";
      } catch (error) {
        suggestionButton.disabled = false;
        onFailure(error);
      }
      return;
    }
    const button = event.target?.closest?.("button[data-open-panel]");
    if (!button || !mountElement?.contains(button)) return;
    if (button.dataset.openPanel === "pomodoro" && onOpenFocus) {
      onOpenFocus(selectedTodoId, selectedTodoId !== null && button.dataset.startTodayFocus === "true");
      return;
    }
    openPanel(button.dataset.openPanel, { focus: true });
  }

  function handleChange(event) {
    if (event.target?.id !== "todayPriorityTodo") return;
    const parsed = Number(event.target.value);
    selectedTodoId = Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
    render();
    const picker = event.target.closest?.("details");
    if (picker && selectedTodoId !== null) {
      picker.open = false;
      picker.querySelector("summary")?.focus();
    }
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
      if (result.secretary?.suggestions?.failed !== true) {
        context.suggestions = Array.isArray(result.secretary?.suggestions?.items)
          ? result.secretary.suggestions.items
          : [];
      }
      if (result.secretary?.workResults?.failed !== true) {
        context.workResults = Array.isArray(result.secretary?.workResults?.items)
          ? result.secretary.workResults.items
          : [];
      }
      if (result.secretary?.researchResults?.failed !== true) {
        context.researchResults = Array.isArray(result.secretary?.researchResults?.items)
          ? result.secretary.researchResults.items
          : [];
      }
      if (result.secretary?.briefing?.failed !== true) {
        context.briefing = result.secretary?.briefing ?? null;
      }
      if (result.secretary?.automationStatus?.failed !== true) {
        context.automation = result.secretary?.automationStatus ?? null;
      }
      view.setReady({
        activityAvailable: result.activity?.available === true,
        activityFailed: result.activity?.failed === true,
        projectsAvailable: result.projects?.available === true,
        projectsFailed: result.projects?.failed === true,
        secretaryFailed: result.secretary?.briefing?.failed === true,
        automationFailed: result.secretary?.automationStatus?.failed === true,
        ...(result.secretary?.briefing?.available === false ? { secretaryAvailable: false } : {}),
        ...(result.secretary?.automationStatus?.available === false ? { automationAvailable: false } : {}),
      });
      return render(now);
    } catch (error) {
      if (initialized && revision === loadRevision) {
        view.setReady({
          activityFailed: true, automationFailed: true,
          projectsFailed: true, secretaryFailed: true,
        });
        render(now);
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
