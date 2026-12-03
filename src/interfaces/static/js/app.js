import { api, isApiKeyFailure } from "./api.js";
import { createVaultWorkspace } from "./workspace-vaults.js";
import {
  handleApiFailure,
  initializeAuth,
  markConnectionReady,
} from "./auth.js";
import {
  initializeChat,
  loadPendingApprovals,
  queueAgentCommand,
} from "./chat.js";
import {
  initializeFocusSession,
  isFocusSessionActive,
  selectFocusTodoForNextSession,
  updateFocusTodoOptions,
} from "./focus-session.js";
import {
  initializeDailyFocus,
  updateDailyFocusTodoOptions,
} from "./daily-focus.js";
import {
  applyMorningBriefings,
  fetchMorningBriefings,
  initializeMorningBriefings,
} from "./morning-briefings.js";
import {
  initializeNavigation,
  getCurrentPanel,
  showPanel,
} from "./navigation.js";
import {
  applyDashboardPanels,
  fetchDashboardPanels,
  initializePanels,
} from "./panels.js";
import {
  initializePomodoroAlerts,
} from "./pomodoro-alerts.js?v=20260728-pomodoro-chime-2";
import {
  initializePomodoro,
  startFocusPomodoro,
} from "./pomodoro.js?v=20260729-daily-cycle-2";
import {
  REFRESH_MODES,
  createRefreshCoordinator,
} from "./refresh-coordinator.js";
import { initializeSession } from "./session.js";
import { state } from "./state.js";
import {
  applyTodos,
  fetchTodos,
  initializeTodos,
} from "./todos.js";
import {
  initializeToday,
  markTodayRefreshIssue,
  updateTodayOverview,
} from "./today.js";

const refreshCoordinator = createRefreshCoordinator();

async function fetchDashboardSnapshot(loadEverything) {
  await api("/health");
  const todos = await fetchTodos();
  if (!loadEverything) return { todos };

  const [panels, briefings] = await Promise.allSettled([
    fetchDashboardPanels(),
    fetchMorningBriefings(),
  ]);
  return { briefings, panels, todos };
}

function handlePartialFailure(error) {
  if (isApiKeyFailure(error)) {
    handleApiFailure(error);
    return true;
  }
  return false;
}

function applyDashboardSnapshot(snapshot, { background, loadEverything }) {
  let hasPartialFailure = false;
  const todoResult = applyTodos(snapshot.todos, { background });
  updateFocusTodoOptions(todoResult.options);
  updateDailyFocusTodoOptions(todoResult.options);
  const todayValues = {
    todos: todoResult.options,
  };

  if (loadEverything && snapshot.panels?.status === "fulfilled") {
    const appliedPanels = applyDashboardPanels(snapshot.panels.value);
    if (Array.isArray(appliedPanels.values.calendar)) {
      todayValues.calendar = appliedPanels.values.calendar;
    }
    for (const error of appliedPanels.failures) {
      hasPartialFailure = true;
      if (handlePartialFailure(error)) return { authBlocked: true };
    }
  } else if (loadEverything) {
    hasPartialFailure = true;
    if (handlePartialFailure(snapshot.panels?.reason)) {
      return { authBlocked: true };
    }
  }

  if (loadEverything && snapshot.briefings?.status === "fulfilled") {
    todayValues.briefings = applyMorningBriefings(
      snapshot.briefings.value,
      { silent: background },
    );
  } else if (loadEverything) {
    hasPartialFailure = true;
    if (!background) {
      document.getElementById("morningBriefingStatus").textContent =
        "Không thể tải bản tin sáng; dữ liệu trước đó vẫn được giữ.";
    }
    if (handlePartialFailure(snapshot.briefings?.reason)) {
      return { authBlocked: true };
    }
  }

  updateTodayOverview(todayValues);
  if (hasPartialFailure) markTodayRefreshIssue();
  return { authBlocked: false, hasPartialFailure };
}

async function runDashboardRefresh({
  foreground = false,
  loadEverything = true,
} = {}) {
  if (state.authBlocked && !foreground) return;
  const authRevision = state.authRevision;
  const mode = foreground
    ? REFRESH_MODES.foreground
    : REFRESH_MODES.background;
  const outcome = await refreshCoordinator.refresh(
    {
      snapshot: () => fetchDashboardSnapshot(loadEverything),
    },
    { mode },
  );
  if (
    !outcome.started ||
    outcome.stale ||
    !refreshCoordinator.isCurrent(outcome.revision) ||
    authRevision !== state.authRevision
  ) {
    return;
  }

  const result = outcome.results.snapshot;
  if (result.status === "rejected") {
    handleApiFailure(result.reason);
    markTodayRefreshIssue();
    return;
  }

  const applied = applyDashboardSnapshot(result.value, {
    background: !foreground,
    loadEverything,
  });
  if (applied.authBlocked || authRevision !== state.authRevision) return;

  markConnectionReady();
  if (loadEverything) {
    try {
      await loadPendingApprovals();
    } catch (error) {
      if (!handlePartialFailure(error)) markTodayRefreshIssue();
    }
  }
}

let vaultWorkspace;

async function loadAll() {
  return runDashboardRefresh({
    foreground: true,
    loadEverything: true,
  });
}

function initializeDashboard() {
  initializeSession();
  initializeNavigation({ defaultPanel: "today" });
  vaultWorkspace = createVaultWorkspace({
    apiRequest: api,
    active: () => getCurrentPanel() === "workspace-vaults",
    blocked: () => state.authBlocked,
    onFailure(error) {
      if (isApiKeyFailure(error)) {
        handleApiFailure(error);
        vaultWorkspace.setAvailable(false);
      }
    },
  });
  const refreshVaults = () => {
    if (!state.apiKey || state.authBlocked) return;
    vaultWorkspace.setAvailable(true);
    void vaultWorkspace.refresh();
  };
  document.getElementById("workspace-vaults-nav").addEventListener("click", refreshVaults);
  window.addEventListener("hashchange", refreshVaults);
  initializeToday({ onOpenPanel: showPanel });
  initializeAuth({ reloadAll: async () => {
    vaultWorkspace.setAvailable(false);
    await loadAll();
    refreshVaults();
  } });
  refreshVaults();
  initializeChat({ reloadAll: loadAll });
  initializeTodos({ onCommand: queueAgentCommand });
  initializePanels({ onCommand: queueAgentCommand });
  initializeFocusSession();
  initializeDailyFocus({
    onStartFocus: (todoId) => {
      const selection = selectFocusTodoForNextSession(todoId);
      return selection.selected
        ? startFocusPomodoro()
        : { started: false, reason: selection.reason };
    },
    onRequestTodoCompletion: (todoId) =>
      queueAgentCommand(`complete_todo #${todoId}`),
    isFocusSessionActive,
  });
  initializePomodoroAlerts();
  initializePomodoro();
  initializeMorningBriefings({
    onFailure(error) {
      if (!handlePartialFailure(error)) markTodayRefreshIssue();
    },
  });

  void runDashboardRefresh({ foreground: true, loadEverything: true });
  let refreshTick = 0;
  window.setInterval(() => {
    refreshTick += 1;
    void runDashboardRefresh({
      foreground: false,
      loadEverything: refreshTick % 2 === 0,
    });
  }, 30_000);
}

initializeDashboard();
