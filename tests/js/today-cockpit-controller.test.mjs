import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const snapshotSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/snapshot.js",
    import.meta.url,
  ),
  "utf8",
);
const snapshotUrl = dataModule(snapshotSource);
const viewUrl = dataModule("export function createTodayCockpitView() { return {}; }");
const requestsUrl = dataModule(`
  export async function loadTodayCockpitContext() { return {}; }
`);
const actionsUrl = dataModule(`
  export async function stageSecretarySuggestion() { return {}; }
`);
const controllerSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/controller.js",
    import.meta.url,
  ),
  "utf8",
);
const { createTodayCockpitController } = await import(dataModule(
  controllerSource
    .replace('"./view.js"', JSON.stringify(viewUrl))
    .replace('"./actions.js"', JSON.stringify(actionsUrl))
    .replace('"./requests.js"', JSON.stringify(requestsUrl))
    .replace('"./snapshot.js"', JSON.stringify(snapshotUrl)),
));

function fixture() {
  const listeners = new Map();
  const mountElement = {
    addEventListener(name, listener) { listeners.set(name, listener); },
    contains(node) { return node?.inside === true; },
    removeEventListener(name) { listeners.delete(name); },
  };
  const captures = {
    issues: 0,
    loading: 0,
    ready: [],
    renderOptions: [],
    renders: [],
  };
  const view = {
    render(snapshot, _now, options) {
      captures.renders.push(snapshot);
      captures.renderOptions.push(options);
      return snapshot;
    },
    setLoading() { captures.loading += 1; },
    setReady(value) { captures.ready.push(value); },
    setRefreshIssue() { captures.issues += 1; },
  };
  return { captures, listeners, mountElement, view };
}

test("Today Cockpit preserves explicit priority across background refresh", async () => {
  const testView = fixture();
  const opened = [];
  const controller = createTodayCockpitController({
    async loadContext() {
      return {
        activity: {
          available: true,
          review: { daily_goals: [{
            completed_sessions: 1,
            local_date: "2026-08-17",
            status: "in_progress",
            target_sessions: 2,
          }] },
        },
        projects: { available: true, projects: [{
          id: 9,
          milestones: [],
          status: "active",
          title: "Project local",
          todos: [{ id: 7 }],
        }] },
      };
    },
    view: testView.view,
  });
  assert.equal(controller.initialize({
    mountElement: testView.mountElement,
    onOpenPanel: (...args) => opened.push(args),
  }), true);

  controller.refresh({
    now: Date.parse("2026-08-17T08:00:00+07:00"),
    values: { todos: [{ id: 7, title: "Todo do người dùng chọn" }] },
  });
  testView.listeners.get("change")({ target: { id: "todayPriorityTodo", value: "7" } });
  assert.equal(controller.snapshot().selectedTodo.id, 7);

  await controller.refresh({
    loadCockpit: true,
    now: Date.parse("2026-08-17T08:00:00+07:00"),
    values: { calendar: [{ start_at: "2026-08-17T09:00:00+07:00", title: "Lịch" }] },
  });
  assert.equal(controller.snapshot().selectedTodo.id, 7);
  assert.equal(controller.snapshot().relatedProjects[0].title, "Project local");
  assert.equal(testView.captures.loading, 1);
  assert.deepEqual(testView.captures.ready, [{
    activityAvailable: true,
    activityFailed: false,
    automationFailed: false,
    projectsAvailable: true,
    projectsFailed: false,
    secretaryFailed: false,
  }]);

  testView.listeners.get("click")({
    target: { closest: () => ({ dataset: { openPanel: "pomodoro" }, inside: true }) },
  });
  assert.deepEqual(opened, [["pomodoro", { focus: true }]]);
  assert.equal(controller.destroy(), true);
});

test("Today refresh clears unavailable selection without implicit proposal", () => {
  const testView = fixture();
  const controller = createTodayCockpitController({ view: testView.view });
  controller.initialize({ mountElement: testView.mountElement });
  controller.refresh({ values: { todos: [{ id: 7, title: "Todo 7" }] } });
  testView.listeners.get("change")({ target: { id: "todayPriorityTodo", value: "7" } });
  controller.refresh({ issue: true, values: { todos: [] } });
  assert.equal(controller.snapshot().selectedTodo, null);
  assert.equal(testView.captures.issues, 1);
  assert.doesNotMatch(controllerSource, /queueAgentCommand|method:\s*["']POST/u);
});

test("opening Focus forwards the current priority and starts only on explicit request", () => {
  const testView = fixture();
  const priorities = [];
  const controller = createTodayCockpitController({
    view: testView.view,
    onOpenFocus: (todoId, start) => priorities.push([todoId, start]),
  });
  controller.initialize({ mountElement: testView.mountElement });
  controller.refresh({ values: { todos: [{ id: 7, title: "Todo 7" }] } });
  const openFocus = (startTodayFocus) => testView.listeners.get("click")({
    target: { closest: () => ({ dataset: { openPanel: "pomodoro", startTodayFocus }, inside: true }) },
  });
  openFocus();
  testView.listeners.get("change")({ target: { id: "todayPriorityTodo", value: "7" } });
  openFocus();
  openFocus("true");
  controller.refresh({ values: { todos: [] } });
  openFocus("true");
  assert.deepEqual(priorities, [[null, false], [7, false], [7, true], [null, false]]);
});

test("Today suggestion requires a user click and stages only its proposal", async () => {
  const testView = fixture();
  const staged = [];
  const controller = createTodayCockpitController({
    async loadContext() {
      return {
        activity: { available: false, review: null },
        projects: { available: false, projects: [] },
        secretary: {
          automationStatus: {
            schema_version: "secretary_automation_status.v1", workflows: [],
          },
          briefing: {
            schema_version: "assistant_daily_briefing.v1",
            fresh_until: "2099-01-01T00:00:00Z",
          },
          researchResults: { items: [] },
          suggestions: { items: [{
            id: "a".repeat(32), kind: "project_missing_next_step",
            priority: "medium", title: "Bước tiếp theo", summary: "Synthetic",
            proposal: { kind: "todo", payload: { title: "Bước tiếp theo" } },
          }] },
          workResults: { items: [] },
        },
      };
    },
    async stageSuggestion(value) { staged.push(value); },
    view: testView.view,
  });
  controller.initialize({ mountElement: testView.mountElement });
  await controller.refresh({ loadCockpit: true });
  assert.deepEqual(staged, []);
  const button = {
    dataset: { secretarySuggestion: "a".repeat(32) },
    disabled: false,
    inside: true,
    textContent: "Tạo đề xuất",
  };
  await testView.listeners.get("click")({ target: { closest: (selector) =>
    selector.includes("data-secretary-suggestion") ? button : null } });
  assert.equal(staged.length, 1);
  assert.equal(button.disabled, true);
  assert.equal(button.textContent, "Đang chờ quyết định");
});

test("Today empty readiness begins only after a successful Todo snapshot", () => {
  const testView = fixture();
  const controller = createTodayCockpitController({ view: testView.view });
  controller.initialize({ mountElement: testView.mountElement });
  assert.equal(testView.captures.renderOptions.at(-1).dataReady, false);

  controller.refresh({ values: { todos: [] } });
  assert.equal(testView.captures.renderOptions.at(-1).dataReady, true);
});
