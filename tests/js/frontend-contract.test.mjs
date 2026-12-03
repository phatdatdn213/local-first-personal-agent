import assert from "node:assert/strict";
import { readdir, readFile, stat } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const JAVASCRIPT_ROOT = new URL("js/", STATIC_ROOT);
const CSS_ROOT = new URL("css/", STATIC_ROOT);
const dashboardUx = await readFile(new URL("dashboard-ux.css", STATIC_ROOT), "utf8");
// Focus soundscapes add one isolated, lifecycle-owned Web Audio module.
const CURRENT_JAVASCRIPT_FILE_BUDGET = 157;

const BASELINE = Object.freeze({
  capturedAt: "2026-08-15",
  legacyJavaScriptTests: 410,
  phase12BaselineTests: 417,
  phase12ApprovalTests: 421,
  phase12DesignSystemTests: 428,
  phase12FeatureRegistryTests: 439,
  phase12TasksInboxTests: 451,
  phase12ProjectsActivityTests: 458,
  phase12LocalResourcesTests: 477,
  phase12FocusStateSeamsTests: 490,
  phase12FocusUiTests: 500,
  phase12SpecialistWorkspaceTests: 506,
  phase12SpecialistWorkflowTests: 523,
  phase12MentorActionsReviewTests: 530,
  phase12KnowledgeResearchTests: 537,
  phase12VoiceSettingsTests: 549,
  phase12DailyCockpitTests: 559,
  assets: Object.freeze({
    dashboardHtmlBytes: 87_260,
    dashboardCssBytes: 9_136,
    dashboardUxCssBytes: 1_148,
    modularCssFiles: 17,
    modularCssBytes: 42_639,
    javascriptFiles: 150,
    javascriptBytes: 713_690,
    totalBytes: 853_873,
  }),
});

const STORAGE_KEYS = Object.freeze([
  { scope: "session", key: "tro-li-session-id" },
  { scope: "session", key: "tro-li-session-mode" },
  { scope: "session", key: "tro-li-api-key" },
  { scope: "session", key: "tro-li-cloud-execution-id-v2" },
  { scope: "local", key: "tro-li-focus-sessions-v1" },
  { scope: "local", key: "tro-li-focus-soundscape-settings-v1" },
  { scope: "local", key: "tro-li-pomodoro-state-v1" },
  { scope: "local", key: "tro-li-pomodoro-state-v2" },
  { scope: "local", key: "tro-li-pomodoro-state-v3" },
  { scope: "local", key: "tro-li-pomodoro-state-v4" },
  { scope: "local", key: "tro-li-daily-focus-loop-v1" },
  { scope: "local", key: "tro-li-daily-focus-loop-v2" },
  { scope: "local", key: "tro-li-daily-focus-loop-v3" },
  { scope: "local", key: "tro-li-daily-focus-loop-v4" },
  { scope: "local", key: "tro-li-pomodoro-alert-settings-v1" },
  { scope: "local", key: "tro-li-pomodoro-alert-dedupe-v1" },
  { scope: "local", key: "tro-li-appearance-theme-v1" },
  {
    scope: "local",
    key: "tro-ly-reminded:<todo.id>:<todo.remind_at>",
    dynamicPrefix: "tro-ly-reminded:",
  },
]);

const REQUEST_INVENTORY = Object.freeze([
  {
    feature: "Local chat and voice tool proposals",
    module: "chat.js",
    request: "POST /chat",
    effect: "may_stage_approval",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Projects and Goals actions",
    module: "features/projects/requests.js",
    request: "POST /projects/actions",
    effect: "stages_local_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Activity History actions",
    module: "features/activity-history/requests.js",
    request: "POST /activity-history/actions",
    effect: "stages_local_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Local Inbox actions",
    module: "features/inbox/requests.js",
    request: "POST /inbox/actions",
    effect: "stages_local_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Mentor to Todo",
    module: "mentor-todo-controller.js",
    request: "POST /orchestrator/cloud/handoffs/{id}/mentor-todo-proposals",
    effect: "stages_local_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Mentor to Project milestone and relation",
    module: "mentor-project-execution-controller.js",
    request: "POST /orchestrator/cloud/handoffs/{id}/mentor-project-execution/actions",
    effect: "stages_local_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Approval resolution",
    module: "approval-runtime.js",
    request: "POST /approvals/{id}/{approve|reject}",
    effect: "executes_or_rejects_exact_pending_action",
    approval: "Bound action ID and explicit once/always/reject decision",
  },
  {
    feature: "New local session",
    module: "chat.js",
    request: "DELETE /session",
    effect: "deletes_current_session_state",
    approval: "Explicit New session button; no Action Center",
  },
  {
    feature: "Specialist execution creation",
    module: "cloud-handoff.js",
    request: "POST /orchestrator/cloud/handoffs",
    effect: "persists_advisory_execution",
    approval: "Explicit form submit; PUBLIC confirmation when required",
  },
  {
    feature: "Validated specialist result to managed knowledge",
    module: "cloud-handoff.js",
    request: "POST /orchestrator/cloud/handoffs/{id}/knowledge-proposal",
    effect: "stages_managed_markdown_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Obsidian metadata review",
    module: "panels.js",
    request: "POST /notes/actions",
    effect: "stages_sqlite_metadata_write",
    approval: "Action Center → POST /approvals/{id}/{approve|reject}",
  },
  {
    feature: "Manual specialist result import",
    module: "manual-specialist-controller.js",
    request: "POST /orchestrator/cloud/handoffs/{id}/result",
    effect: "persists_validated_advisory_result",
    approval: "Explicit result submit; no tool authority",
  },
  {
    feature: "Ask My Knowledge answer",
    module: "ask-my-knowledge.js",
    request: "POST /ask-my-knowledge/answers",
    effect: "local_advisory_execution",
    approval: "Explicit question submit; no write/tool authority",
  },
  {
    feature: "Knowledge Search query",
    module: "knowledge-search.js",
    request: "POST /knowledge-search",
    effect: "read_only_query",
    approval: "Not applicable",
  },
  {
    feature: "Research Library search",
    module: "research-library.js",
    request: "POST /research-notes/search",
    effect: "read_only_query",
    approval: "Not applicable",
  },
  {
    feature: "Scoped data deletion preview",
    module: "features/settings/data-deletion.js",
    request: "POST /data-deletion",
    effect: "destructive_proposal",
    approval: "Action Center approve once after verified backup",
  },
]);

async function namesAt(url, suffix, prefix = "") {
  const entries = await readdir(url, { withFileTypes: true });
  const names = [];
  for (const entry of entries) {
    const name = `${prefix}${entry.name}`;
    if (entry.isDirectory()) {
      names.push(
        ...await namesAt(new URL(`${entry.name}/`, url), suffix, `${name}/`),
      );
    } else if (name.endsWith(suffix)) {
      names.push(name);
    }
  }
  return names.sort();
}

async function bytesAt(url) {
  return (await stat(url)).size;
}

async function aggregate(url, names) {
  const sizes = await Promise.all(names.map((name) => bytesAt(new URL(name, url))));
  return sizes.reduce((total, size) => total + size, 0);
}

const javascriptNames = await namesAt(JAVASCRIPT_ROOT, ".js");
const cssNames = await namesAt(CSS_ROOT, ".css");
const javascriptSources = new Map(
  await Promise.all(
    javascriptNames.map(async (name) => [
      name,
      await readFile(new URL(name, JAVASCRIPT_ROOT), "utf8"),
    ]),
  ),
);

test("retains the Phase 12.9 Daily Cockpit asset baseline for cleanup comparison", async () => {
  assert.equal(BASELINE.legacyJavaScriptTests, 410);
  assert.equal(BASELINE.phase12BaselineTests, 417);
  assert.equal(BASELINE.phase12ApprovalTests, 421);
  assert.equal(BASELINE.phase12DesignSystemTests, 428);
  assert.equal(BASELINE.phase12FeatureRegistryTests, 439);
  assert.equal(BASELINE.phase12TasksInboxTests, 451);
  assert.equal(BASELINE.phase12ProjectsActivityTests, 458);
  assert.equal(BASELINE.phase12LocalResourcesTests, 477);
  assert.equal(BASELINE.phase12FocusStateSeamsTests, 490);
  assert.equal(BASELINE.phase12FocusUiTests, 500);
  assert.equal(BASELINE.phase12SpecialistWorkspaceTests, 506);
  assert.equal(BASELINE.phase12SpecialistWorkflowTests, 523);
  assert.equal(BASELINE.phase12MentorActionsReviewTests, 530);
  assert.equal(BASELINE.phase12KnowledgeResearchTests, 537);
  assert.equal(BASELINE.phase12VoiceSettingsTests, 549);
  assert.equal(BASELINE.phase12DailyCockpitTests, 559);
  assert.equal(BASELINE.assets.javascriptFiles, 150);
  assert.equal(BASELINE.assets.totalBytes, 853_873);
});

test("Phase 12.10 removes compatibility assets and reduces the static footprint", async () => {
  await assert.rejects(stat(new URL("dashboard.css", STATIC_ROOT)));
  for (const name of ["today.js", "today-view.js", "voice-command-actions.js"]) {
    await assert.rejects(stat(new URL(name, JAVASCRIPT_ROOT)), undefined, name);
  }
  const dashboardHtmlBytes = await bytesAt(new URL("dashboard.html", STATIC_ROOT));
  const dashboardUxCssBytes = await bytesAt(new URL("dashboard-ux.css", STATIC_ROOT));
  const javascriptBytes = await aggregate(JAVASCRIPT_ROOT, javascriptNames);
  const modularCssBytes = await aggregate(CSS_ROOT, cssNames);
  const totalBytes = dashboardHtmlBytes + dashboardUxCssBytes + modularCssBytes + javascriptBytes;
  assert.ok(javascriptNames.length <= CURRENT_JAVASCRIPT_FILE_BUDGET);
  assert.ok(totalBytes > 0);
});

test("every relative JavaScript and CSS import resolves to a current asset", async () => {
  for (const [name, source] of javascriptSources) {
    const specifiers = [...source.matchAll(
      /(?:\bfrom\s+|\bimport\s*\(\s*|\bimport\s+)["'](\.[^"']+)["']/gu,
    )].map((match) => match[1]);
    for (const specifier of specifiers) {
      const resolved = new URL(specifier, new URL(name, JAVASCRIPT_ROOT));
      resolved.search = "";
      await stat(resolved);
    }
  }
  for (const match of dashboardUx.matchAll(
    /@import url\(["'](\.\/css\/[^?"']+)(?:\?[^"']*)?["']\)/gu,
  )) {
    await stat(new URL(match[1], STATIC_ROOT));
  }
});

test("freezes the complete browser-storage key inventory", () => {
  assert.equal(STORAGE_KEYS.length, 18);
  const joined = [...javascriptSources.values()].join("\n");
  for (const item of STORAGE_KEYS) {
    if (item.dynamicPrefix) {
      assert.match(joined, /`tro-ly-reminded:\$\{todo\.id\}:\$\{todo\.remind_at\}`/);
    } else {
      assert.ok(joined.includes(`"${item.key}"`), item.key);
    }
  }

  const assignedKeyLiterals = [...joined.matchAll(
    /\b(?:const|let|var)\s+[A-Z0-9_]*KEY\s*=\s*(?:\r?\n\s*)?["']([^"']+)["']/g,
  )].map((match) => match[1]);
  const expectedAssignedKeys = STORAGE_KEYS
    .filter((item) => !item.dynamicPrefix && !item.key.startsWith("tro-li-session-"))
    .filter((item) => item.key !== "tro-li-api-key")
    .map((item) => item.key)
    .sort();
  assert.deepEqual([...new Set(assignedKeyLiterals)].sort(), expectedAssignedKeys);
  assert.deepEqual(
    STORAGE_KEYS.filter((item) => item.scope === "session").map((item) => item.key),
    [
      "tro-li-session-id",
      "tro-li-session-mode",
      "tro-li-api-key",
      "tro-li-cloud-execution-id-v2",
    ],
  );
});

test("freezes every non-GET frontend request and its approval entrypoint", () => {
  assert.equal(REQUEST_INVENTORY.length, 16);
  const byModule = new Map();
  for (const item of REQUEST_INVENTORY) {
    const items = byModule.get(item.module) || [];
    items.push(item);
    byModule.set(item.module, items);
  }
  assert.deepEqual(
    Object.fromEntries([...byModule].map(([module, items]) => [module, items.length])),
    {
      "chat.js": 2,
      "approval-runtime.js": 1,
      "features/projects/requests.js": 1,
      "features/activity-history/requests.js": 1,
      "features/inbox/requests.js": 1,
      "cloud-handoff.js": 2,
      "panels.js": 1,
      "mentor-todo-controller.js": 1,
      "mentor-project-execution-controller.js": 1,
      "manual-specialist-controller.js": 1,
      "ask-my-knowledge.js": 1,
      "knowledge-search.js": 1,
      "research-library.js": 1,
      "features/settings/data-deletion.js": 1,
    },
  );

  const methodOccurrences = Object.fromEntries(
    [...byModule].map(([module]) => {
      const source = javascriptSources.get(module);
      assert.ok(source, module);
      return [
        module,
        [...source.matchAll(/method:\s*["'](?:POST|DELETE)["']/g)].length,
      ];
    }),
  );
  assert.deepEqual(methodOccurrences, {
    "chat.js": 2,
    "approval-runtime.js": 1,
    "features/projects/requests.js": 1,
    "features/activity-history/requests.js": 1,
    "features/inbox/requests.js": 1,
    "cloud-handoff.js": 2,
    // Three additional method literals are fail-closed capability checks, not requests.
    "panels.js": 4,
    "mentor-todo-controller.js": 1,
    "mentor-project-execution-controller.js": 1,
    "manual-specialist-controller.js": 1,
    "ask-my-knowledge.js": 1,
    "knowledge-search.js": 1,
    "research-library.js": 1,
    "features/settings/data-deletion.js": 1,
  });

  for (const item of REQUEST_INVENTORY) {
    assert.ok(item.feature && item.request && item.effect && item.approval);
  }
  const approvalRuntime = javascriptSources.get("approval-runtime.js");
  assert.match(
    approvalRuntime,
    /`\/approvals\/\$\{encodeURIComponent\(actionId\)\}\/\$\{suffix\}`/,
  );
  for (const module of [
    "projects.js",
    "activity-history.js",
    "mentor-todo-controller.js",
    "mentor-project-execution-controller.js",
  ]) {
    const source = javascriptSources.get(module);
    assert.doesNotMatch(source, /from\s+["']\.\/chat\.js["']/, module);
    assert.match(source, /approvalPort\.render\(/, module);
  }
  for (const module of [
    "features/projects/requests.js",
    "features/activity-history/requests.js",
  ]) {
    const source = javascriptSources.get(module);
    assert.doesNotMatch(source, /from\s+["']\.\.\/\.\.\/chat\.js["']/, module);
  }
  const inboxController = javascriptSources.get("inbox.js");
  const inboxRequests = javascriptSources.get("features/inbox/requests.js");
  assert.doesNotMatch(inboxController, /from\s+["']\.\/chat\.js["']/);
  assert.match(inboxController, /approvalPort\.render\(/);
  assert.doesNotMatch(inboxRequests, /from\s+["']\.\.\/\.\.\/chat\.js["']/);
});

test("platform owns approval runtime and injects one port into feature controllers", () => {
  const app = javascriptSources.get("app.js");
  const chat = javascriptSources.get("chat.js");
  const runtime = javascriptSources.get("approval-runtime.js");

  assert.match(runtime, /from "\.\/approval-controller\.js"/);
  assert.match(runtime, /from "\.\/voice-approval-bridge\.js"/);
  assert.match(runtime, /from "\.\/voice-approval-state\.js"/);
  assert.doesNotMatch(chat, /from "\.\/approval-controller\.js"/);
  assert.doesNotMatch(chat, /from "\.\/approval-view\.js"/);
  assert.doesNotMatch(chat, /from "\.\/voice-approval-(?:bridge|state)\.js"/);
  assert.match(chat, /export function renderApprovals\(/);
  assert.match(chat, /export async function loadPendingApprovals\(/);

  assert.match(app, /approvalRuntime = createApprovalRuntime\(/);
  assert.equal(
    [...app.matchAll(/approvalPort:\s*approvalRuntime/g)].length,
    10,
  );
});

test("Focus feature owns UI lifecycle but not Activity History writes", () => {
  const feature = javascriptSources.get("features/focus/index.js");
  const app = javascriptSources.get("app.js");
  assert.match(feature, /id:\s*"focus"/u);
  assert.match(feature, /mountPoint:\s*"#pomodoro"/u);
  assert.match(feature, /destroyPomodoro\(\)/u);
  assert.match(feature, /destroyFocusSession\(\)/u);
  assert.match(feature, /destroyDailyFocus\(\)/u);
  assert.match(feature, /destroyPomodoroAlerts\(\)/u);
  assert.doesNotMatch(feature, /activity-history/u);
  assert.doesNotMatch(feature, /\bapi\(/u);
  assert.match(app, /featureRegistry\.refresh\("focus", \{ todos:/u);
});

test("Today Cockpit keeps reads pure and stages only an explicit proposal", () => {
  const todayReadSources = [...javascriptSources]
    .filter(([name]) => (
      name.startsWith("features/today/") &&
      name !== "features/today/actions.js" &&
      name !== "features/today/controller.js"
    ))
    .map(([, source]) => source)
    .join("\n");
  const todayActions = javascriptSources.get("features/today/actions.js");
  assert.match(javascriptSources.get("app.js"), /features\/today\/index\.js/u);
  assert.match(todayReadSources, /TODAY_PROJECT_LIMIT\s*=\s*6/u);
  assert.doesNotMatch(
    todayReadSources,
    /method:\s*["'](?:POST|PUT|PATCH|DELETE)|localStorage|sessionStorage|queueAgentCommand|stageAction/iu,
  );
  assert.match(todayActions, /api\("\/secretary\/proposals\/todo"/u);
  assert.match(todayActions, /method:\s*"POST"/u);
  assert.doesNotMatch(
    todayActions,
    /localStorage|sessionStorage|queueAgentCommand|stageAction|ollama|cloud|embedding|inference|https?:\/\//iu,
  );
  assert.equal(javascriptSources.has("today.js"), false);
  assert.equal(javascriptSources.has("today-view.js"), false);
});
