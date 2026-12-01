import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/activity-history.js", import.meta.url),
  "utf8",
);
const source = rawSource
  .replace(
    '"./access-capabilities.js?v=20260916-todo-preview-1"',
    stub(`
      export const dashboardRequestAllowed = (...args) =>
        globalThis.__activityTest.requestAllowed(...args);
    `),
  )
  .replace(
    '"./features/activity-history/requests.js?v=20260829-phase23-daily-work-4"',
    stub(`
      export const fetchActivityProjects = (...args) => globalThis.__activityTest.requests.fetchProjects(...args);
      export const fetchActivityReview = (...args) => globalThis.__activityTest.requests.fetchReview(...args);
      export const fetchActivitySchema = (...args) => globalThis.__activityTest.requests.fetchSchema(...args);
      export const stageActivityAction = (...args) => globalThis.__activityTest.requests.stageAction(...args);
    `),
  )
  .replace(
    '"./focus-session-events.js"',
    stub(`
      export const subscribeFocusSessionEnds = (fn) => {
        globalThis.__activityTest.listener = fn;
        return () => { globalThis.__activityTest.unsubscribed += 1; };
      };
    `),
  )
  .replace(
    '"./activity-history-view.js"',
    stub(`
      const call = (name, ...args) => globalThis.__activityTest.view.push([name, ...args]);
      export const renderActivityCoverage = (value) => call("coverage", value);
      export const renderActivityFocusDraft = (value) => call("draft", value);
      export const renderActivityProjects = (value) => call("projects", value);
      export const renderActivityReview = (value) => call("review", value);
      export const setActivityPermissions = (value) => call("permissions", value);
    `),
  )
  .replace(
    '"./session.js"',
    stub("export const rememberActiveSession = (...args) => globalThis.__activityTest.sessions.push(args);"),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.document.getElementById(id);"),
  );
const activity = await import(dataModule(source));

const approvalPort = {
  render(items) {
    globalThis.__activityTest.approvals.push(items);
  },
};

class FakeElement {
  constructor() {
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }
}

function installDocument() {
  const ids = [
    "activityHistoryStatus", "saveActivityFocusButton", "dailyTargetDate",
    "dailyTargetSessions", "saveDailyTargetButton", "clearDailyTargetButton", "activityReviewPeriod",
    "activityReviewAnchor", "refreshActivityReviewButton", "activityProjectSelect",
    "activityReflection",
  ];
  const nodes = new Map(ids.map((id) => [id, new FakeElement()]));
  nodes.get("dailyTargetSessions").value = "1";
  nodes.get("activityReviewPeriod").value = "daily";
  globalThis.document = { getElementById(id) { return nodes.get(id); } };
  return nodes;
}

function fixture(requests, { requestAllowed = () => true } = {}) {
  globalThis.__activityTest = {
    requests,
    requestAllowed,
    approvals: [],
    sessions: [],
    view: [],
    listener: null,
    unsubscribed: 0,
  };
}

test("does not import browser history and stages only a new completion preview", async () => {
  const nodes = installDocument();
  const calls = [];
  fixture({
    async fetchSchema() {
      calls.push({ request: "schema" });
      return { ready: true, history_started_at: "2026-08-12T00:00:00Z" };
    },
    async fetchReview(values) {
      calls.push({ request: "review", values });
      return { start_date: "2026-08-12", end_date: "2026-08-12" };
    },
    async fetchProjects() {
      calls.push({ request: "projects" });
      return { items: [] };
    },
    async stageAction(payload) {
      calls.push({ request: "action", payload });
      return { session_id: "session-8", pending_approval: { id: "approval-8" } };
    },
  });
  const controller = activity.createActivityHistoryController({ approvalPort });
  assert.equal(controller.initialize(), true);
  assert.equal(controller.initialize(), false);
  assert.equal(await controller.refresh(), true);
  assert.equal(typeof globalThis.__activityTest.listener, "function");
  globalThis.__activityTest.listener({
    record: {
      id: "phase-new",
      todoId: 7,
      todoTitle: "Synthetic",
      startedAt: Date.parse("2026-08-12T01:00:00Z"),
      completedAt: Date.parse("2026-08-12T01:25:00Z"),
      durationSeconds: 1500,
      endStatus: "completed",
    },
  });
  nodes.get("activityReflection").value = "Tiến triển rõ ràng";
  nodes.get("saveActivityFocusButton").listeners.get("click")();
  await new Promise((resolve) => setTimeout(resolve, 0));

  const action = calls.find((call) => call.request === "action");
  assert.ok(action);
  const payload = action.payload;
  assert.equal(payload.action, "record_focus_session");
  assert.equal(payload.session_id, "phase-new");
  assert.equal(payload.todo_id, 7);
  assert.equal(payload.duration_seconds, 1500);
  assert.equal(payload.end_status, "completed");
  assert.equal(payload.reflection, "Tiến triển rõ ràng");
  assert.deepEqual(globalThis.__activityTest.sessions, [["session-8", "local_assistant"]]);
  assert.equal(globalThis.__activityTest.approvals[0][0].id, "approval-8");
  assert.doesNotMatch(rawSource, /localStorage\.(?:getItem|setItem)/u);
  assert.equal(controller.destroy(), true);
  assert.equal(globalThis.__activityTest.unsubscribed, 1);
  assert.equal(nodes.get("saveActivityFocusButton").listeners.size, 0);
});

test("schema gate disables backend writes and states migration requirement", async () => {
  installDocument();
  fixture({
    async fetchSchema() {
      return { ready: false, migration_required: true };
    },
  });
  const controller = activity.createActivityHistoryController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), false);
  assert.equal(
    globalThis.__activityTest.view.some(
      ([name, value]) =>
        name === "permissions" &&
        value.readEnabled === false &&
        value.writeEnabled === false,
    ),
    true,
  );
  assert.match(
    globalThis.document.getElementById("activityHistoryStatus").textContent,
    /Lịch sử hoạt động chưa được chuẩn bị/u,
  );
  controller.destroy();
});

test("work profile reads review without subscribing or issuing Activity writes", async () => {
  const nodes = installDocument();
  const calls = [];
  fixture(
    {
      async fetchSchema() {
        calls.push("schema");
        return { ready: true, history_started_at: "2026-08-12T00:00:00Z" };
      },
      async fetchReview() {
        calls.push("review");
        return { start_date: "2026-08-12", end_date: "2026-08-12" };
      },
      async fetchProjects() {
        calls.push("projects");
        throw new Error("read-only Activity UI must not load write selector data");
      },
      async stageAction() {
        calls.push("action");
        throw new Error("read-only Activity UI must not stage writes");
      },
    },
    {
      requestAllowed(path, options) {
        return !(
          path === "/activity-history/actions" && options.method === "POST"
        );
      },
    },
  );
  const controller = activity.createActivityHistoryController({ approvalPort });
  controller.initialize();

  assert.equal(await controller.refresh(), true);
  assert.deepEqual(calls, ["schema", "review"]);
  assert.equal(globalThis.__activityTest.listener, null);
  assert.equal(nodes.get("saveActivityFocusButton").listeners.has("click"), false);
  assert.equal(nodes.get("saveDailyTargetButton").listeners.has("click"), false);
  assert.equal(
    globalThis.__activityTest.view.some(
      ([name, value]) =>
        name === "permissions" &&
        value.readEnabled === true &&
        value.writeEnabled === false,
    ),
    true,
  );
  assert.equal(
    await controller.stageAction({ action: "set_daily_focus_target" }),
    false,
  );
  assert.deepEqual(calls, ["schema", "review"]);
  controller.destroy();
});

test("daily target keeps exact deterministic action payload", async () => {
  const nodes = installDocument();
  const payloads = [];
  fixture({
    async fetchSchema() { return { ready: true }; },
    async fetchReview() { return { start_date: "2026-08-12", end_date: "2026-08-12" }; },
    async fetchProjects() { return { items: [] }; },
    async stageAction(payload) {
      payloads.push(payload);
      return { session_id: "session-9", pending_approval: { id: "approval-9" } };
    },
  });
  const controller = activity.createActivityHistoryController({ approvalPort });
  controller.initialize();
  await controller.refresh();
  nodes.get("dailyTargetDate").value = "2026-08-20";
  nodes.get("dailyTargetSessions").value = "3";
  nodes.get("saveDailyTargetButton").listeners.get("click")();
  await new Promise((resolve) => setTimeout(resolve, 0));
  nodes.get("clearDailyTargetButton").listeners.get("click")();
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.deepEqual(payloads, [{
    action: "set_daily_focus_target",
    local_date: "2026-08-20",
    timezone: controller.timezone,
    target_sessions: 3,
  }, {
    action: "clear_daily_focus_target",
    local_date: "2026-08-20",
    timezone: controller.timezone,
  }]);
  controller.destroy();
});

test("canonical Focus readback retires only the saved draft", async () => {
  const nodes = installDocument();
  let recorded = false;
  let submitted = 0;
  fixture({
    async fetchSchema() { return { ready: true }; },
    async fetchReview({ focusSessionId }) {
      return { focus_session_recorded: recorded && focusSessionId === "phase-saved" };
    },
    async fetchProjects() { return { items: [] }; },
    async stageAction() { submitted += 1; },
  });
  const controller = activity.createActivityHistoryController({ approvalPort });
  controller.initialize();
  await controller.refresh();
  globalThis.__activityTest.listener({
    record: { id: "phase-saved", completedAt: Date.now(), durationSeconds: 1500 },
  });
  nodes.get("activityReflection").value = "Synthetic reflection";
  await controller.refresh({ background: true });
  assert.equal(nodes.get("activityReflection").value, "Synthetic reflection");
  recorded = true;
  await controller.refresh({ background: true });
  assert.deepEqual(globalThis.__activityTest.view.filter(([name]) => name === "draft").at(-1), [
    "draft", null,
  ]);
  assert.equal(nodes.get("activityReflection").value, "");
  nodes.get("saveActivityFocusButton").listeners.get("click")();
  assert.equal(submitted, 0);
  controller.destroy();
});

test("dashboard wires Activity through registry with deterministic review", async () => {
  const [dashboard, app, feature, requests] = await Promise.all([
    readFile(new URL("../../src/interfaces/static/dashboard.html", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/app.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/activity-history/index.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/activity-history/requests.js", import.meta.url), "utf8"),
  ]);
  assert.match(dashboard, /id="activityCoverage"/u);
  assert.match(dashboard, /không được tự nhập/u);
  assert.match(dashboard, /id="activityReviewSummary"/u);
  assert.match(dashboard, /Báo cáo này không gọi AI/u);
  assert.match(dashboard, /id="activityHistory"[\s\S]*?data-feature-mount="activity-history"/u);
  assert.match(app, /createActivityHistoryFeature/u);
  assert.match(app, /featureRegistry\.mount\("activity-history"\)/u);
  assert.doesNotMatch(app, /\binitializeActivityHistory\(/u);
  assert.match(feature, /mountPoint:\s*"#activityHistory"/u);
  assert.doesNotMatch(rawSource, /export function initializeActivityHistory/u);
  assert.equal((requests.match(/method:\s*"POST"/gu) || []).length, 1);
  assert.doesNotMatch(rawSource, /api\(["']\/chat|ollama|cloud/iu);
});
