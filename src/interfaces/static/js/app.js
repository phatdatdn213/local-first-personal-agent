import { createPersonalOsWorkspace } from "./personal-os.js";
import {
  createVaultWorkspace,
  localWorkspaceHandoffUrl,
  mainDashboardHandoffUrl,
  renderVaultReminders,
} from "./workspace-vaults.js";
import { api, isApiKeyFailure, loadAccessCapabilities } from "./api.js?v=20260916-todo-preview-1";
import { createApprovalRuntime } from "./approval-runtime.js";
import { currentAccessCapabilities, dashboardRequestAllowed } from "./access-capabilities.js?v=20260916-todo-preview-1";
import {
  CONNECTION_STATES,
  getConnectionState,
  handleApiFailure,
  initializeAuth,
  isBackgroundRefreshBlocked,
  markConnectionReady,
} from "./auth.js?v=20260916-todo-preview-1";
import {
  createConnectionRecoveryView,
} from "./connection-recovery-view.js?v=20260901-ux-refresh-1";
import {
  initializeChat,
  queueAgentCommand,
} from "./chat.js";
import { initializeSpecialistWorkspace } from "./cloud-handoff.js?v=20260916-todo-preview-1";
import { initializeKnowledgeWorkspace } from "./knowledge-workspace.js?v=20260916-todo-preview-1";
import { createInboxFeature } from "./features/inbox/index.js?v=20260916-todo-preview-1";
import { createActivityHistoryFeature } from "./features/activity-history/index.js?v=20260916-todo-preview-1";
import { createMorningBriefingsFeature } from "./features/morning-briefings/index.js";
import { lockSessionToLocal, rememberActiveSession } from "./session.js";
import { createProjectsFeature } from "./features/projects/index.js?v=20260916-todo-preview-1";
import {
  createCalendarFeature,
  createMemoriesFeature,
  createNotesFeature,
} from "./features/resources/index.js?v=20260916-todo-preview-1";
import { createSettingsFeature } from "./features/settings/index.js?v=20260901-ux-refresh-2";
import { stageTodoProposal } from "./features/tasks/requests.js";
import {
  createTasksFeature,
  fetchTodos,
} from "./features/tasks/index.js?v=20260916-todo-preview-1";
import {
  createFocusFeature,
} from "./features/focus/index.js?v=20260901-ux-refresh-1";
import { createFeatureRegistry } from "./feature-registry.js";
import {
  DASHBOARD_PANEL_CHANGE_EVENT,
  getCurrentPanel,
  initializeNavigation,
  showPanel,
} from "./navigation.js?v=20260901-ux-fixes-1";
import {
  REFRESH_MODES,
  createRefreshCoordinator,
} from "./refresh-coordinator.js";
import { initializeSession } from "./session.js";
import { state } from "./state.js";
import { createTodayFeature } from "./features/today/index.js";
import { element } from "./ui.js";
import {
  createOptionalVoiceSpeechRuntime,
} from "./voice-speech-runtime.js?v=20260815-voice-settings-1";

const refreshCoordinator = createRefreshCoordinator();
let latestReadableAssistantResponse = "";
let approvalRuntime = null;
let personalOsWorkspace = null;
let vaultWorkspace = null;
let chatController = null;
let optionalVoiceRuntime = null;
let specialistWorkspaceController = null;
let knowledgeWorkspaceController = null;
let featureRegistry = null;
let focusFeature = null;
let connectionRecoveryView = null;

function refreshTodayFeature({ issue = false, values } = {}) {
  return featureRegistry?.refresh("today", { issue, values });
}

function markTodayRefreshIssue() {
  return refreshTodayFeature({ issue: true });
}

function handleReadableAssistantResponse(value) {
  latestReadableAssistantResponse = String(value ?? "");
  optionalVoiceRuntime?.setResponse(latestReadableAssistantResponse);
  renderChatVoiceSettings();
}

function renderChatVoiceSettings() {
  const voiceStatus = optionalVoiceRuntime?.getStatus();
  element("chatVoiceSettings").hidden = !latestReadableAssistantResponse ||
    voiceStatus?.state !== "disabled";
}

function openTodoCreateSurface() {
  showPanel("chat", { focus: true });
  element("chatInput").focus();
  return true;
}

function openFocusSurface() {
  showPanel("pomodoro");
  element("focusDestinationHeading").focus();
}

async function requestFocusedTodoCompletion(todoId) {
  const capabilities = currentAccessCapabilities();
  if (capabilities?.profile === "local_full") return queueAgentCommand(`complete_todo #${todoId}`);
  if (capabilities?.remoteWriteCapabilities?.todoComplete !== true ||
      !dashboardRequestAllowed("/todos/proposals", { method: "POST" })) {
    return { submitted: false };
  }
  const proposal = await stageTodoProposal({ action: "complete_todo", todo_id: todoId });
  rememberActiveSession(proposal.session_id, "local_assistant");
  approvalRuntime.captureSource("pomodoro", element("requestTodoCompletionButton"));
  approvalRuntime.render([proposal.pending_approval]);
  return { submitted: true };
}

function openTodoDeletionSurface() {
  const panel = element("dataDeletionSettings");
  if (panel.hidden) return;
  showPanel("profile");
  const group = element("dataDeletionGroup");
  if (!group.disabled && group.value !== "todos") {
    group.value = "todos";
    group.dispatchEvent(new Event("change"));
  }
  panel.open = true;
  panel.querySelector("summary").focus();
}

async function fetchDashboardSnapshot() {
  await api("/health");
  const capabilities = await loadAccessCapabilities();
  personalOsWorkspace?.refresh(capabilities);
  vaultWorkspace?.setAccess({
    direct: Boolean(state.apiKey) && capabilities.profile === "local_full" &&
      dashboardRequestAllowed("/workspace-vaults"),
    localHandoffUrl: localWorkspaceHandoffUrl({
      profile: capabilities.profile,
      locationRef: window.location,
    }),
    mainDashboardHandoffUrl: mainDashboardHandoffUrl({
      profile: capabilities.profile,
      locationRef: window.location,
    }),
  });
  const todos = await fetchTodos();
  return { capabilities, todos };
}

function handlePartialFailure(error) {
  if (isApiKeyFailure(error)) {
    handleApiFailure(error);
    return true;
  }
  return false;
}

function applyDashboardSnapshot(snapshot, { background }) {
  renderVaultReminders(
    snapshot.capabilities.profile === "local_full" ? snapshot.todos : [],
    snapshot.capabilities.runtimeCapabilities.timezone || undefined,
  );
  const chatAvailable = snapshot.capabilities.runtimeCapabilities.chat &&
    dashboardRequestAllowed("/chat", { method: "POST" });
  if (chatAvailable && snapshot.capabilities.profile === "tailnet_work_write") lockSessionToLocal();
  element("chatSessionControls").hidden = !chatAvailable;
  element("chatComposer").hidden = !chatAvailable;
  const chatAvailability = element("chatAvailability");
  chatAvailability.hidden = chatAvailable;
  chatAvailability.textContent = chatAvailable
    ? ""
    : "Trò chuyện chưa khả dụng qua kết nối này. Bạn vẫn có thể mở Hôm nay để xem công việc và lịch.";
  const todoResult = featureRegistry.refresh("tasks", {
    background,
    todos: snapshot.todos,
  });
  featureRegistry.refresh("focus", { todos: todoResult.options });
  const todayValues = {
    focus: focusFeature.snapshot(),
    todos: todoResult.options,
  };
  refreshTodayFeature({ values: todayValues });
  return { authBlocked: false };
}

const LOCAL_RESOURCE_FEATURES = Object.freeze([
  ["calendar", "calendar"],
  ["notes", null],
  ["memories", null],
  ["profile", null],
  ["morning-briefings", "briefings"],
]);

async function refreshLocalResourceFeatures({ background = false } = {}) {
  const settled = await Promise.allSettled(
    LOCAL_RESOURCE_FEATURES.map(([featureId]) =>
      featureRegistry.refresh(featureId, { background }),
    ),
  );
  let hasPartialFailure = false;
  const todayValues = {};
  for (const [index, result] of settled.entries()) {
    const [, todayKey] = LOCAL_RESOURCE_FEATURES[index];
    if (result.status === "rejected") {
      hasPartialFailure = true;
      if (handlePartialFailure(result.reason)) {
        return { authBlocked: true, hasPartialFailure, todayValues };
      }
      continue;
    }
    if (result.value?.failures?.length) hasPartialFailure = true;
    if (
      todayKey &&
      Object.prototype.hasOwnProperty.call(result.value?.values || {}, todayKey)
    ) {
      todayValues[todayKey] = result.value.values[todayKey];
    }
  }
  return {
    authBlocked: state.authBlocked,
    hasPartialFailure,
    todayValues,
  };
}

async function runDashboardRefresh({
  foreground = false,
  loadEverything = true,
} = {}) {
  if (isBackgroundRefreshBlocked() && !foreground) {
    return {
      connectionState: getConnectionState(),
      ready: false,
      skipped: true,
    };
  }
  const authRevision = state.authRevision;
  const mode = foreground
    ? REFRESH_MODES.foreground
    : REFRESH_MODES.background;
  const outcome = await refreshCoordinator.refresh(
    {
      snapshot: fetchDashboardSnapshot,
    },
    { mode },
  );
  if (
    !outcome.started ||
    outcome.stale ||
    !refreshCoordinator.isCurrent(outcome.revision) ||
    authRevision !== state.authRevision
  ) {
    return {
      connectionState: getConnectionState(),
      ready: false,
      stale: true,
    };
  }

  const result = outcome.results.snapshot;
  if (result.status === "rejected") {
    handleApiFailure(result.reason);
    markTodayRefreshIssue();
    return {
      connectionState: getConnectionState(),
      ready: false,
    };
  }

  const applied = applyDashboardSnapshot(result.value, {
    background: !foreground,
  });
  if (applied.authBlocked || authRevision !== state.authRevision) {
    return {
      connectionState: getConnectionState(),
      ready: false,
    };
  }

  if (loadEverything) {
    const resources = await refreshLocalResourceFeatures({
      background: !foreground,
    });
    if (resources.authBlocked || authRevision !== state.authRevision) {
      return {
        connectionState: getConnectionState(),
        ready: false,
      };
    }
    refreshTodayFeature({
      issue: resources.hasPartialFailure,
      values: resources.todayValues,
    });
  }

  const reconnecting = isBackgroundRefreshBlocked();
  markConnectionReady();
  if (reconnecting || foreground) void vaultWorkspace?.refresh();
  if (loadEverything) {
    try {
      await approvalRuntime?.loadPendingApprovals();
    } catch (error) {
      if (!handlePartialFailure(error)) markTodayRefreshIssue();
    }
  }
  return {
    connectionState: CONNECTION_STATES.ready,
    ready: true,
  };
}

async function loadAll({ sourcePanel = null } = {}) {
  const result = await runDashboardRefresh({
    foreground: true,
    loadEverything: true,
  });
  if (result?.ready === true) {
    const optionalResults = await Promise.allSettled([
      knowledgeWorkspaceController?.refreshLibrary({ background: true }),
      featureRegistry?.refresh("projects", { background: true }),
      featureRegistry?.refresh("activity-history", { background: true }),
      featureRegistry?.refresh("inbox", { background: sourcePanel !== "inbox" }),
      featureRegistry?.refresh("today", {
        loadCockpit: true,
        values: { focus: focusFeature?.snapshot() ?? null },
      }),
    ]);
    for (const result of optionalResults) {
      if (result.status === "rejected") {
        if (!handlePartialFailure(result.reason)) markTodayRefreshIssue();
      }
    }
  }
  return result;
}

async function reloadAfterAuthChange() {
  personalOsWorkspace?.clear();
  vaultWorkspace?.setAvailable(false);
  renderVaultReminders([]);
  const result = await loadAll();
  if (result?.ready !== true || !specialistWorkspaceController) return result;
  try {
    await specialistWorkspaceController.refresh();
  } catch (error) {
    if (!handlePartialFailure(error)) markTodayRefreshIssue();
  }
  return result;
}

function initializeDashboard() {
  initializeSession();
  initializeNavigation({
    defaultPanel: "today",
    verticalLayout: window.matchMedia?.("(min-width: 58rem)"),
  });
  element("chatOpenToday").addEventListener("click", () => showPanel("today", { focus: true }));
  element("chatOpenCalendar").addEventListener("click", () => showPanel("calendar", { focus: true }));
  element("dashboardFocusClock").addEventListener("click", openFocusSurface);
  element("chatVoiceSettings").addEventListener("click", () => {
    showPanel("profile");
    element("enableSpeechFeaturesButton").focus();
  });
  connectionRecoveryView = createConnectionRecoveryView({
    onOpenSettings: () => {
      showPanel("profile");
      element("apiKey")?.focus();
    },
    onRetry: reloadAfterAuthChange,
  });
  initializeAuth({
    connectionView: connectionRecoveryView,
    reloadAll: reloadAfterAuthChange,
  });
  approvalRuntime = createApprovalRuntime({
    requestAllowed: dashboardRequestAllowed,
    onAssistantResponse(message) {
      chatController?.setResponse(message);
    },
    reloadAll: loadAll,
  });
  personalOsWorkspace = createPersonalOsWorkspace({ apiRequest: api, approvalPort: approvalRuntime });
  vaultWorkspace = createVaultWorkspace({
    apiRequest: api,
    active: () => getCurrentPanel() === "workspace-vaults",
    blocked: isBackgroundRefreshBlocked,
    async stageReminder(payload, button, statusElement) {
      const proposal = await api("/workspace-vaults/reminders", {
        method: "POST", isolatedProposal: true, body: JSON.stringify(payload),
      });
      rememberActiveSession(proposal.session_id, "local_assistant");
      approvalRuntime.captureSource("workspace-vaults", button);
      approvalRuntime.render([proposal.pending_approval]);
      approvalRuntime.trackStatus(proposal.pending_approval.id, statusElement);
    },
    onFailure(error) {
      if (handlePartialFailure(error) && !state.apiKey) vaultWorkspace.setAvailable(false);
    },
  });
  focusFeature = createFocusFeature({
    onRequestTodoCompletion: requestFocusedTodoCompletion,
  });
  optionalVoiceRuntime = createOptionalVoiceSpeechRuntime({
    focusStarter: () => focusFeature?.startFocusPomodoro() ?? {
      started: false,
      reason: "not_initialized",
    },
    navigate: showPanel,
    prefillResearchDraft: (topic) =>
      specialistWorkspaceController?.prefillResearchDraft(topic) ?? {
        prepared: false,
      },
    queueAgentCommand,
  });
  optionalVoiceRuntime.setResponse(latestReadableAssistantResponse);
  optionalVoiceRuntime.subscribeStatus(renderChatVoiceSettings);
  featureRegistry = createFeatureRegistry({
    features: [
      createTodayFeature({
        onOpenPanel: showPanel,
        onOpenFocus: (todoId, start) => {
          if (todoId !== null) {
            const result = focusFeature.selectFocusTodoForNextSession(todoId);
            if (start && result.selected) focusFeature.startFocusPomodoro();
          }
          openFocusSurface();
        },
        onOpenDecisions: (button) => {
          approvalRuntime.captureSource("today", button);
          element("actionCenterButton").click();
        },
        onProposalStaged: () => approvalRuntime.loadPendingApprovals(),
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createTasksFeature({
        approvalPort: approvalRuntime,
        onCommand: queueAgentCommand,
        onOpenCreate: openTodoCreateSurface,
        onOpenDeletion: openTodoDeletionSurface,
      }),
      focusFeature,
      createInboxFeature({
        approvalPort: approvalRuntime,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createProjectsFeature({
        approvalPort: approvalRuntime,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createActivityHistoryFeature({
        approvalPort: approvalRuntime,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createCalendarFeature({
        approvalPort: approvalRuntime,
        rememberActiveSession,
        onCommand: queueAgentCommand,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createNotesFeature({
        approvalPort: approvalRuntime,
        rememberActiveSession,
        onCommand: queueAgentCommand,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createMemoriesFeature({
        onCommand: queueAgentCommand,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
      createSettingsFeature({
        approvalPort: approvalRuntime,
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
        voiceRuntime: optionalVoiceRuntime,
      }),
      createMorningBriefingsFeature({
        onFailure(error) {
          if (!handlePartialFailure(error)) markTodayRefreshIssue();
        },
      }),
    ],
  });
  featureRegistry.mount("today");
  featureRegistry.mount("tasks");
  featureRegistry.mount("inbox");
  chatController = initializeChat({
    approvalPort: approvalRuntime,
    reloadAll: loadAll,
    onReadableAssistantResponse: handleReadableAssistantResponse,
  });
  specialistWorkspaceController = initializeSpecialistWorkspace({
    approvalPort: approvalRuntime,
    onFailure(error) {
      if (!handlePartialFailure(error)) markTodayRefreshIssue();
    },
  });
  knowledgeWorkspaceController = initializeKnowledgeWorkspace({
    onCommand: queueAgentCommand,
    onOpenPanel: showPanel,
    subscribeSpecialistAvailability:
      specialistWorkspaceController.subscribeAvailability,
    onFailure(error) {
      if (!handlePartialFailure(error)) markTodayRefreshIssue();
    },
  });
  featureRegistry.mount("projects");
  featureRegistry.mount("activity-history");
  featureRegistry.mount("calendar");
  featureRegistry.mount("notes");
  featureRegistry.mount("memories");
  featureRegistry.mount("profile");
  featureRegistry.mount("morning-briefings");
  featureRegistry.mount("focus");
  window.addEventListener(DASHBOARD_PANEL_CHANGE_EVENT, () => {
    void vaultWorkspace.refresh();
    if (getCurrentPanel() === "today") {
      refreshTodayFeature({ values: { focus: focusFeature.snapshot() } });
    }
  });
  void loadAll();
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
