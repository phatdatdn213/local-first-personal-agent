import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const JAVASCRIPT_ROOT = new URL("js/", STATIC_ROOT);
const dashboard = await readFile(new URL("dashboard.html", STATIC_ROOT), "utf8");
async function filesAt(url, prefix = "") {
  const entries = await readdir(url, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const name = `${prefix}${entry.name}`;
    if (entry.isDirectory()) {
      files.push(...await filesAt(new URL(`${entry.name}/`, url), `${name}/`));
    } else if (name.endsWith(".js")) {
      files.push(name);
    }
  }
  return files.sort();
}

const javascriptFiles = await filesAt(JAVASCRIPT_ROOT);
const controllers = await Promise.all(
  javascriptFiles.map(async (name) => ({
    name,
    source: await readFile(new URL(name, JAVASCRIPT_ROOT), "utf8"),
  })),
);

const EXPECTED_PANELS = Object.freeze([
  "today",
  "inbox",
  "todos",
  "projects",
  "pomodoro",
  "chat",
  "knowledge-search",
  "calendar",
  "notes",
  "morning-briefings",
  "workspace-vaults",
  "cloud-handoff",
  "memories",
  "profile",
]);

const PRIMARY_NAVIGATION = Object.freeze([
  ["chat", "Trò chuyện"],
  ["today", "Hôm nay"],
  ["inbox", "Hộp nhận"],
  ["todos", "Công việc"],
  ["pomodoro", "Tập trung"],
]);

const SECONDARY_GROUPS = Object.freeze({
  "Kiến thức": ["knowledge-search"],
  "Lịch &amp; Ghi chú": ["calendar", "notes", "morning-briefings"],
  "Xem lại": ["cloud-handoff"],
  "Cài đặt": ["memories", "profile"],
});

const REQUIRED_SHELL_IDS = Object.freeze([
  "actionCenterButton",
  "actionCenterCount",
  "status",
  "connectionRecovery",
  "apiKey",
  "applyApiKeyButton",
  "forgetApiKeyButton",
  "api-key-status",
  "enableSpeechFeaturesButton",
  "settingsOptionalVoiceStatus",
  "primaryNavigation",
  "speechInputToolbar",
  "actionCenter",
  "actionCenterHeading",
  "closeActionCenterButton",
  "actionCenterStatus",
  "approval-list",
  "toastRegion",
]);

const FEATURE_VIEW_CONTRACTS = Object.freeze([
  {
    feature: "tasks",
    panel: "todos",
    source: "todo-view.js",
    exportName: "TODO_VIEW_IDS",
    ids: [
      "enableNotificationsButton",
      "notification-status",
      "todo-reminder-alerts",
      "todos-list",
      "remoteTodoCreateForm",
      "remoteTodoCreateTitle",
      "remoteTodoCreateDescription",
      "remoteTodoCreateDue",
      "remoteTodoCreateInterval",
      "remoteTodoRepeatWeekday",
      "remoteTodoRepeatMonthday",
      "todoRepeatRules",
      "todoRepeatRulesList",
      "remoteTodoCreateStatus",
    ],
  },
  {
    feature: "inbox",
    panel: "inbox",
    source: "inbox-view.js",
    exportName: "INBOX_VIEW_IDS",
    ids: [
      "inboxCaptureContent",
      "inboxCaptureForm",
      "inboxInputType",
      "inboxList",
      "inboxNextButton",
      "inboxPageStatus",
      "inboxPreviousButton",
      "refreshInboxButton",
      "inboxStateFilter",
      "inboxStatus",
    ],
  },
]);

function captures(source, pattern) {
  return [...source.matchAll(pattern)].map((match) => match[1]);
}

function dashboardIds() {
  return captures(dashboard, /\bid="([^"]+)"/g);
}

function staticControllerIds() {
  const references = new Map();
  const patterns = [
    /\belement\(\s*["']([^"']+)["']\s*\)/g,
    /\bgetElementById\(\s*["']([^"']+)["']\s*\)/g,
    /\bquerySelector\(\s*["']#([A-Za-z][\w:-]*)["']\s*\)/g,
  ];
  for (const controller of controllers) {
    for (const pattern of patterns) {
      for (const id of captures(controller.source, pattern)) {
        const owners = references.get(id) || [];
        owners.push(controller.name);
        references.set(id, owners);
      }
    }
  }
  return references;
}

function featureViewIds() {
  return new Set(FEATURE_VIEW_CONTRACTS.flatMap((contract) => contract.ids));
}

test("dashboard has no duplicate static DOM IDs", () => {
  const ids = dashboardIds();
  const counts = new Map();
  for (const id of ids) counts.set(id, (counts.get(id) || 0) + 1);
  const duplicates = [...counts]
    .filter(([, count]) => count > 1)
    .map(([id, count]) => `${id} (${count})`);
  assert.deepEqual(duplicates, []);
});

test("every navigation target resolves to one valid dashboard panel", () => {
  const navigationTargets = captures(dashboard, /\bdata-panel="([^"]+)"/g);
  const panelIds = captures(
    dashboard,
    /<section\b[^>]*\bid="([^"]+)"[^>]*\bclass="[^"]*\bpanel\b[^"]*"/g,
  );
  assert.deepEqual([...navigationTargets].sort(), [...EXPECTED_PANELS].sort());
  assert.deepEqual([...panelIds].sort(), [...EXPECTED_PANELS].sort());
  assert.equal(new Set(navigationTargets).size, navigationTargets.length);
});

test("each navigation destination and the More trigger have one decorative icon", () => {
  const nav = dashboard.match(/<nav\b[^>]*id="primaryNavigation"[^>]*>([\s\S]*?)<\/nav>/u)?.[1];
  assert.ok(nav);
  const buttons = [...nav.matchAll(/<button\b[^>]*data-panel="([^"]+)"[^>]*>([\s\S]*?)<\/button>/gu)];
  assert.equal(buttons.length, EXPECTED_PANELS.length);
  for (const [, panel, body] of buttons) {
    assert.equal([...body.matchAll(/class="nav-icon" aria-hidden="true"/gu)].length, 1, panel);
  }
  assert.match(nav, /<summary>\s*<span class="nav-icon" aria-hidden="true">[\s\S]*?<span>Thêm<\/span><\/summary>/u);
});

test("navigation exposes conversation with the primary capabilities and keeps four bounded groups", () => {
  const primaryMarkup = dashboard.match(
    /<div class="nav-primary-tabs"[^>]*>([\s\S]*?)<\/div>/,
  )?.[1];
  assert.ok(primaryMarkup);
  assert.match(
    dashboard,
    /<div class="nav-primary-tabs"[^>]*>[\s\S]*?<\/div>\s*<details class="nav-more"/u,
  );
  const primaryTargets = captures(primaryMarkup, /\bdata-panel="([^"]+)"/g);
  assert.deepEqual(
    primaryTargets,
    PRIMARY_NAVIGATION.map(([panel]) => panel),
  );
  for (const [panel, label] of PRIMARY_NAVIGATION) {
    assert.match(
      primaryMarkup,
      new RegExp(
        `<button[^>]*data-panel="${panel}"[^>]*>[\\s\\S]*?${label}[\\s\\S]*?<\\/button>`,
      ),
    );
  }

  for (const [label, panels] of Object.entries(SECONDARY_GROUPS)) {
    const groupLabel = label.replace("/", "\\/");
    assert.match(
      dashboard,
      new RegExp(
        `class="nav-menu-group"[\\s\\S]*?${groupLabel}[\\s\\S]*?${panels
          .map((panel) => `data-panel="${panel}"`)
          .join("[\\s\\S]*?")}`,
      ),
    );
  }
});

test("required dashboard shell elements exist exactly once", () => {
  const ids = dashboardIds();
  for (const requiredId of REQUIRED_SHELL_IDS) {
    assert.equal(
      ids.filter((id) => id === requiredId).length,
      1,
      `required shell ID ${requiredId}`,
    );
  }
  assert.match(dashboard, /<main\b[^>]*>/);
  assert.match(dashboard, /<nav\b[^>]*\bid="primaryNavigation"/);
  assert.match(
    dashboard,
    /<\/nav>[\s\S]*?<section[\s\S]*?id="connectionRecovery"[\s\S]*?role="region"[\s\S]*?aria-label="Khôi phục kết nối trang chính"[\s\S]*?aria-live="polite"[\s\S]*?hidden[\s\S]*?<\/section>[\s\S]*?<main\b/u,
  );
});

test("connection recovery has platform ownership and no data or retry authority", () => {
  const recoveryView = controllers.find(
    (item) => item.name === "connection-recovery-view.js",
  )?.source;
  const app = controllers.find((item) => item.name === "app.js")?.source;
  const auth = controllers.find((item) => item.name === "auth.js")?.source;
  assert.ok(recoveryView);
  assert.ok(app);
  assert.ok(auth);
  assert.match(app, /createConnectionRecoveryView\(\{/u);
  assert.match(app, /onOpenSettings:\s*\(\)\s*=>\s*\{[\s\S]*showPanel\("profile"\);[\s\S]*element\("apiKey"\)\?\.focus\(\);[\s\S]*\}/u);
  assert.match(app, /onRetry:\s*reloadAfterAuthChange/u);
  assert.match(auth, /isBackgroundRefreshBlocked/u);
  assert.match(app, /isBackgroundRefreshBlocked\(\)\s*&&\s*!foreground/u);
  assert.doesNotMatch(
    recoveryView,
    /\b(?:fetch|api|setInterval|setTimeout|sessionStorage|localStorage|showPanel)\b|console\./u,
  );
  assert.doesNotMatch(recoveryView, /apiKey|API key|profile/u);
});

test("Today Cockpit is the sole Today surface with explicit local action destinations", () => {
  const todayPanel = dashboard.match(
    /<section id="today"[\s\S]*?<section id="chat"/u,
  )?.[0];
  assert.ok(todayPanel);
  assert.equal((todayPanel.match(/data-today-legacy-summary/gu) || []).length, 0);
  assert.equal((todayPanel.match(/data-today-cockpit/gu) || []).length, 1);
  const dailyOrder = ["todayPriorityHeading", "todayCalendarHeading", "todayDecisionsHeading", "todayFocusHeading", "todayProjectHeading", "personalOsWorkspace"];
  const positions = dailyOrder.map((id) => todayPanel.indexOf(`id="${id}"`));
  assert.ok(positions.every((position, index) => position >= 0 && (!index || position > positions[index - 1])));
  for (const id of [
    "todayPriorityTodo",
    "todayPlanSummary",
    "todayRelatedProjects",
    "todayCockpitNextEvent",
    "todayDailyTarget",
    "todayFocusState",
    "todayCockpitStatus",
    "todaySecretaryDecisions",
    "todaySecretaryWorkResults",
    "todaySecretarySuggestions",
  ]) {
    assert.equal((todayPanel.match(new RegExp(`id="${id}"`, "gu")) || []).length, 1);
  }
  assert.deepEqual(
    captures(todayPanel, /data-open-panel="([^"]+)"/g).sort(),
    [
      "calendar",
      "pomodoro",
      "projects",
      "todos",
    ],
  );
  assert.doesNotMatch(todayPanel, /<form\b|data-todo-action|data-project-status/u);
});

test("Settings owns API key and optional local Voice without exposing a value", () => {
  const settingsPanel = dashboard.match(
    /<section\s+id="profile"[\s\S]*?<\/main>/u,
  )?.[0];
  assert.ok(settingsPanel);
  assert.match(settingsPanel, /id="apiKey"/u);
  assert.match(settingsPanel, /id="speechInputToolbar"/u);
  assert.match(settingsPanel, /id="speechOutputStatus"/u);
  assert.match(settingsPanel, /id="enableSpeechFeaturesButton"/u);
  assert.match(settingsPanel, /id="appearanceThemeClean"[\s\S]*value="clean"/u);
  assert.match(settingsPanel, /id="appearanceThemeCloudy"[\s\S]*value="cloudy"/u);
  assert.match(settingsPanel, /id="appearanceThemeFocus"[\s\S]*value="focus"/u);
  const apiInput = settingsPanel.match(/<input[\s\S]*?id="apiKey"[\s\S]*?\/>/u)?.[0];
  assert.ok(apiInput);
  assert.match(apiInput, /type="password"/u);
  assert.doesNotMatch(apiInput, /\bvalue=/u);
});

test("Specialist Workspace exposes three explicit channel surfaces", () => {
  const channels = captures(
    dashboard,
    /\bdata-specialist-channel="([^"]+)"/g,
  );
  assert.deepEqual(channels, ["local", "manual", "cloud"]);
  for (const id of [
    "specialistLocalChannel",
    "specialistManualChannel",
    "specialistCloudChannel",
    "specialistWorkspaceStatus",
  ]) {
    assert.equal(
      dashboardIds().filter((candidate) => candidate === id).length,
      1,
      id,
    );
  }
  assert.match(
    dashboard,
    /id="specialistCloudChannel"[\s\S]*?Kênh này vẫn bị khóa/u,
  );
});

test("Tasks and Inbox expose empty feature mounts with code-owned view IDs", () => {
  for (const contract of FEATURE_VIEW_CONTRACTS) {
    assert.match(
      dashboard,
      new RegExp(
        `<section id="${contract.panel}" class="panel" ` +
          `data-feature-mount="${contract.feature}"><\\/section>`,
      ),
    );
    const source = controllers.find((item) => item.name === contract.source)?.source;
    assert.ok(source, contract.source);
    const body = source.match(
      new RegExp(
        `export const ${contract.exportName} = Object\\.freeze\\(\\{([\\s\\S]*?)\\}\\);`,
      ),
    )?.[1];
    assert.ok(body, contract.exportName);
    assert.deepEqual(captures(body, /:\s*"([^"]+)"/g), contract.ids);
  }
});

test("Projects and Activity expose static compatibility mounts for registry ownership", () => {
  assert.match(
    dashboard,
    /<section id="projects" class="panel" data-feature-mount="projects">/u,
  );
  assert.match(
    dashboard,
    /<details[\s\S]*?id="activityHistory"[\s\S]*?data-feature-mount="activity-history"/u,
  );
  const app = controllers.find((item) => item.name === "app.js")?.source || "";
  assert.match(app, /createProjectsFeature/u);
  assert.match(app, /createActivityHistoryFeature/u);
  assert.match(app, /featureRegistry\.mount\("projects"\)/u);
  assert.match(app, /featureRegistry\.mount\("activity-history"\)/u);
});

test("local resource panels expose grouped compatibility mounts", () => {
  const contracts = [
    ["calendar", "calendar-notes"],
    ["notes", "calendar-notes"],
    ["morning-briefings", "calendar-notes"],
    ["memories", "settings-profile"],
    ["profile", "settings-profile"],
  ];
  for (const [panel, group] of contracts) {
    assert.match(
      dashboard,
      new RegExp(
        `id="${panel}"[\\s\\S]*?data-feature-group="${group}"[\\s\\S]*?` +
          `data-feature-mount="${panel}"`,
      ),
    );
  }
  const app = controllers.find((item) => item.name === "app.js")?.source || "";
  for (const [panel] of contracts) {
    assert.match(app, new RegExp(`featureRegistry\\.mount\\("${panel}"\\)`));
  }
});

test("Focus is one explicit feature destination with a stable legacy panel ID", () => {
  assert.match(
    dashboard,
    /<section[\s\S]*?id="pomodoro"[\s\S]*?data-feature-mount="focus"[\s\S]*?aria-labelledby="focusDestinationHeading"/u,
  );
  assert.match(
    dashboard,
    /<h2 id="focusDestinationHeading" tabindex="-1">Tập trung<\/h2>/u,
  );
  const app = controllers.find((item) => item.name === "app.js")?.source || "";
  assert.match(app, /createFocusFeature/u);
  assert.match(app, /featureRegistry\.mount\("focus"\)/u);
  assert.doesNotMatch(app, /initializePomodoro\(/u);
  assert.doesNotMatch(app, /initializeFocusSession\(/u);
  assert.doesNotMatch(app, /initializeDailyFocus\(/u);
});

test("Knowledge is one destination with four independently owned surfaces", () => {
  assert.match(
    dashboard,
    /id="knowledge-search"[\s\S]*?data-feature-mount="knowledge-workspace"/u,
  );
  assert.deepEqual(
    captures(dashboard, /\bdata-knowledge-workspace-tab="([^"]+)"/g),
    ["search", "answer", "library", "public_research"],
  );
  for (const id of [
    "knowledgeSearchSurface",
    "askKnowledgeSurface",
    "research-library",
    "publicResearchSurface",
    "publicResearchCapabilityStatus",
  ]) {
    assert.equal(
      dashboardIds().filter((candidate) => candidate === id).length,
      1,
      id,
    );
  }
  const app = controllers.find((item) => item.name === "app.js")?.source || "";
  assert.match(app, /initializeKnowledgeWorkspace/u);
  assert.doesNotMatch(app, /initializeKnowledgeSearch\(/u);
  assert.doesNotMatch(app, /initializeAskMyKnowledge\(/u);
  assert.doesNotMatch(app, /initializeResearchLibrary\(/u);
});

test("every literal DOM ID used by a JavaScript controller exists", () => {
  const ids = new Set([...dashboardIds(), ...featureViewIds()]);
  const missing = [...staticControllerIds()]
    .filter(([id]) => !ids.has(id))
    .map(([id, owners]) => `${id} <- ${owners.join(", ")}`);
  assert.deepEqual(missing, []);
});
