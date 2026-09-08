import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const channelSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-execution-channel.js",
    import.meta.url,
  ),
  "utf8",
);
let source = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-workspace.js",
    import.meta.url,
  ),
  "utf8",
);
source = source
  .replace(
    '"./access-capabilities.js?v=20260831-phase26-release-1"',
    stub(`
      export const dashboardRequestAllowed = () =>
        globalThis.__workspaceTest.handoffAllowed !== false;
    `),
  )
  .replace(
    '"./api.js"',
    stub("export const api = (...args) => globalThis.__workspaceTest.api(...args);"),
  )
  .replace(
    '"./handoff-review-center.js?v=20260901-ux-refresh-1"',
    stub(`
      export const initializeHandoffReviewCenter = ({onFailure}) => {
        globalThis.__workspaceTest.reviewInitializations += 1;
        globalThis.__workspaceTest.reviewFailureHandler = onFailure;
        return Object.freeze({
          async refresh() { globalThis.__workspaceTest.reviewRefreshes += 1; },
        });
      };
    `),
  )
  .replace(
    '"./specialist-execution-channel.js"',
    JSON.stringify(dataModule(channelSource)),
  )
  .replace(
    '"./specialist-workspace-view.js?v=20260901-ux-refresh-1"',
    stub(`
      export const applySpecialistWorkspaceAvailability = (value) => {
        globalThis.__workspaceTest.rendered.push(value);
        return Object.freeze({
          apiAvailable: value.api_available === true,
          localAvailable: value.local_available === true,
          localWorkflows: Object.freeze([...(value.local_workflows || [])]),
          manualAvailable: value.manual_available === true,
        });
      };
      export const setSpecialistStatusRefreshPending = (value) => {
        globalThis.__workspaceTest.pending.push(value);
      };
      export const setSpecialistWorkspaceStatus = (...args) => {
        globalThis.__workspaceTest.status = args;
      };
    `),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = () => globalThis.__workspaceTest.refreshButton;"),
  );
const workspace = await import(dataModule(source));

function tick() {
  return new Promise((resolve) => setImmediate(resolve));
}

function harness({ failure = null } = {}) {
  const listeners = [];
  const calls = [];
  globalThis.__workspaceTest = {
    api(path, options) {
      calls.push({ options, path });
      if (failure) return Promise.reject(failure);
      return Promise.resolve({
        available: true,
        api_available: false,
        local_available: true,
        local_workflows: ["email_draft", "learning_plan"],
        manual_available: true,
        message: "Local và Manual sẵn sàng; Cloud đang tắt.",
      });
    },
    handoffAllowed: true,
    pending: [],
    reviewInitializations: 0,
    reviewRefreshes: 0,
    refreshButton: {
      addEventListener(type, listener) {
        listeners.push({ listener, type });
      },
    },
    rendered: [],
    status: [],
  };
  return { calls, listeners };
}

test("coordinates one status preflight and restores only after it succeeds", async () => {
  const { calls, listeners } = harness();
  const availability = [];
  let restoreCount = 0;
  const coordinator = workspace.createSpecialistWorkspaceCoordinator({
    onAvailability(value) {
      availability.push(value);
    },
    async restoreSession() {
      restoreCount += 1;
    },
  });

  assert.equal(coordinator.initialize(), true);
  assert.equal(coordinator.initialize(), false);
  await tick();

  assert.deepEqual(calls, [
    { options: undefined, path: "/orchestrator/cloud/status" },
  ]);
  assert.equal(listeners.length, 1);
  assert.equal(listeners[0].type, "click");
  assert.equal(globalThis.__workspaceTest.reviewInitializations, 1);
  assert.equal(restoreCount, 1);
  assert.deepEqual(availability.at(-1), {
    apiAvailable: false,
    localAvailable: true,
    localWorkflows: ["email_draft", "learning_plan"],
    manualAvailable: true,
  });
  assert.equal(coordinator.availability().apiAvailable, false);
  assert.deepEqual(globalThis.__workspaceTest.pending, [true, false]);

  const firstRefresh = coordinator.refreshStatus();
  const coalescedRefresh = coordinator.refreshStatus();
  assert.equal(firstRefresh, coalescedRefresh);
  await firstRefresh;
  assert.equal(calls.length, 2);
  assert.deepEqual(globalThis.__workspaceTest.pending, [
    true,
    false,
    true,
    false,
  ]);

  await coordinator.refresh();
  assert.equal(calls.length, 3);
  assert.equal(globalThis.__workspaceTest.reviewRefreshes, 1);
});

test("fails closed without fallback, restore, or a second request", async () => {
  const failure = new Error("preflight unavailable");
  const { calls } = harness({ failure });
  const failures = [];
  let restoreCount = 0;
  const coordinator = workspace.createSpecialistWorkspaceCoordinator({
    onFailure(error) {
      failures.push(error);
    },
    async restoreSession() {
      restoreCount += 1;
    },
  });

  await assert.rejects(coordinator.refreshStatus(), /preflight unavailable/u);

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, "/orchestrator/cloud/status");
  assert.equal(restoreCount, 0);
  assert.deepEqual(failures, [failure]);
  assert.deepEqual(coordinator.availability(), {
    apiAvailable: false,
    localAvailable: false,
    localWorkflows: [],
    manualAvailable: false,
  });
  assert.deepEqual(globalThis.__workspaceTest.pending, [true, false]);
  assert.deepEqual(globalThis.__workspaceTest.status, [
    "Không thể kiểm tra bộ điều phối trên máy. Dữ liệu không bị thay đổi; hãy tải lại sau.",
    "error",
  ]);
});

test("publishes bounded availability to subscribers and supports unsubscribe", async () => {
  harness();
  const coordinator = workspace.createSpecialistWorkspaceCoordinator();
  const observed = [];
  const unsubscribe = coordinator.subscribeAvailability((value) => {
    observed.push(value);
  });

  assert.deepEqual(observed, [
    {
      apiAvailable: false,
      localAvailable: false,
      localWorkflows: [],
      manualAvailable: false,
    },
  ]);
  await coordinator.refreshStatus();
  assert.equal(observed.length, 2);
  assert.equal(observed[1].manualAvailable, true);
  assert.equal(observed[1].apiAvailable, false);

  assert.equal(unsubscribe(), true);
  await coordinator.refreshStatus();
  assert.equal(observed.length, 2);
});

test("remote status is readable but publishes no handoff authority", async () => {
  const { calls } = harness();
  globalThis.__workspaceTest.handoffAllowed = false;
  const coordinator = workspace.createSpecialistWorkspaceCoordinator();

  await coordinator.refreshStatus();

  assert.equal(calls.length, 1);
  assert.deepEqual(coordinator.availability(), {
    apiAvailable: false,
    localAvailable: false,
    localWorkflows: [],
    manualAvailable: false,
  });
  assert.match(
    globalThis.__workspaceTest.rendered.at(-1).message,
    /Trợ lý trên máy chỉ đọc/u,
  );
});
