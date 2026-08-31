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
const requestsUrl = dataModule("export async function loadTodayCockpitContext() { return {}; }");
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
    projectsAvailable: true,
    projectsFailed: false,
  }]);

  testView.listeners.get("click")({
    target: { closest: () => ({ dataset: { openPanel: "pomodoro" }, inside: true }) },
  });
  assert.deepEqual(opened, [["pomodoro", { focus: true }]]);
  assert.equal(controller.destroy(), true);
});

test("Today refresh clears unavailable selection and never stages a write", () => {
  const testView = fixture();
  const controller = createTodayCockpitController({ view: testView.view });
  controller.initialize({ mountElement: testView.mountElement });
  controller.refresh({ values: { todos: [{ id: 7, title: "Todo 7" }] } });
  testView.listeners.get("change")({ target: { id: "todayPriorityTodo", value: "7" } });
  controller.refresh({ issue: true, values: { todos: [] } });
  assert.equal(controller.snapshot().selectedTodo, null);
  assert.equal(testView.captures.issues, 1);
  assert.doesNotMatch(controllerSource, /stageAction|queueAgentCommand|method:\s*["']POST/u);
});

test("Today empty readiness begins only after a successful Todo snapshot", () => {
  const testView = fixture();
  const controller = createTodayCockpitController({ view: testView.view });
  controller.initialize({ mountElement: testView.mountElement });
  assert.equal(testView.captures.renderOptions.at(-1).dataReady, false);

  controller.refresh({ values: { todos: [] } });
  assert.equal(testView.captures.renderOptions.at(-1).dataReady, true);
});
