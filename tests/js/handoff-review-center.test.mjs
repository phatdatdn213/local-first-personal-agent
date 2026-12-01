import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const rawControllerSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/handoff-review-center.js",
    import.meta.url,
  ),
  "utf8",
);
const controllerSource = rawControllerSource
  .replace(
    '"./access-capabilities.js?v=20260916-todo-preview-1"',
    stub("export const dashboardRequestAllowed = () => globalThis.__reviewTest.allowed !== false;"),
  )
  .replace(
    '"./api.js"',
    stub("export const api = (...args) => globalThis.__reviewTest.api(...args);"),
  )
  .replace(
    '"./handoff-review-view.js?v=20260901-ux-refresh-1"',
    stub(`
      const call = (name, ...args) => globalThis.__reviewTest.calls.push([name, ...args]);
      export const closeHandoffReviewDetail = () => call("close");
      export const renderHandoffReviewDetail = (value) => call("detail", value);
      export const renderHandoffReviewList = (...args) => call("list", ...args);
      export const renderHandoffReviewPagination = (value) => call("page", value);
      export const setHandoffReviewBusy = (value) => call("busy", value);
      export const setHandoffReviewStatus = (...args) => call("status", ...args);
    `),
  )
  .replace(
    '"./ui.js"',
    stub(`
      export function element(id) {
        return globalThis.document.getElementById(id);
      }
    `),
  );
const controller = await import(dataModule(controllerSource));

class FakeElement {
  constructor() {
    this.dataset = {};
    this.disabled = false;
    this.listeners = new Map();
    this.value = "";
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) || [];
    callbacks.push(callback);
    this.listeners.set(type, callbacks);
  }

  contains() {
    return true;
  }

  dispatch(type, event = {}) {
    for (const callback of this.listeners.get(type) || []) {
      callback({ preventDefault() {}, ...event });
    }
  }
}

function installDocument() {
  const nodes = new Map();
  for (const id of [
    "handoffReviewState",
    "handoffReviewRefresh",
    "handoffReviewPrev",
    "handoffReviewNext",
    "handoffReviewList",
    "handoffReviewCloseDetail",
  ]) {
    nodes.set(id, new FakeElement());
  }
  globalThis.document = {
    getElementById(id) {
      return nodes.get(id) || null;
    },
  };
  return nodes;
}

function flush() {
  return new Promise((resolve) => setImmediate(resolve));
}

test("a profile-blocked review does not call the API or report a refresh failure", async () => {
  installDocument();
  const calls = [];
  globalThis.__reviewTest = { allowed: false, calls, api: () => assert.fail("Unexpected request") };
  assert.deepEqual(await controller.refreshHandoffReviewCenter({ background: true }), []);
  assert.ok(calls.some(([kind, message]) => kind === "status" && /Quyền truy cập/u.test(message)));
});

test("loads bounded pages, filters current states, and fetches safe detail", async () => {
  const nodes = installDocument();
  const paths = [];
  globalThis.__reviewTest = {
    calls: [],
    async api(path) {
      paths.push(path);
      if (path.includes("/executions/")) {
        return { execution_id: "a".repeat(32), state: "needs_review" };
      }
      return {
        items: [{ execution_id: "a".repeat(32), state: "needs_review" }],
        next_offset: null,
      };
    },
  };

  controller.initializeHandoffReviewCenter();
  await flush();
  assert.equal(
    paths[0],
    "/orchestrator/cloud/executions?limit=10&offset=0",
  );

  nodes.get("handoffReviewState").value = "needs_review";
  nodes.get("handoffReviewState").dispatch("change");
  await flush();
  assert.equal(
    paths[1],
    "/orchestrator/cloud/executions?limit=10&offset=0&state=needs_review",
  );

  const button = {
    dataset: { executionId: "a".repeat(32) },
    disabled: false,
  };
  nodes.get("handoffReviewList").dispatch("click", {
    target: { closest: () => button },
  });
  await flush();
  assert.equal(
    paths[2],
    `/orchestrator/cloud/executions/${"a".repeat(32)}`,
  );
  assert.equal(button.disabled, false);
  assert.equal(
    globalThis.__reviewTest.calls.some(([name]) => name === "detail"),
    true,
  );
});

test("wires the read-only center through Specialist Workspace without lifecycle mutation controls", async () => {
  const [appSource, dashboardSource, workspaceSource] = await Promise.all([
    readFile(
      new URL("../../src/interfaces/static/js/app.js", import.meta.url),
      "utf8",
    ),
    readFile(
      new URL("../../src/interfaces/static/dashboard.html", import.meta.url),
      "utf8",
    ),
    readFile(
      new URL("../../src/interfaces/static/js/specialist-workspace.js", import.meta.url),
      "utf8",
    ),
  ]);

  assert.doesNotMatch(appSource, /initializeHandoffReviewCenter/);
  assert.match(workspaceSource, /initializeHandoffReviewCenter/);
  assert.match(workspaceSource, /reviewCenter = initializeReviewCenter/);
  for (const id of [
    "handoffReviewState",
    "handoffReviewList",
    "handoffReviewDetail",
    "handoffReviewPrev",
    "handoffReviewNext",
  ]) {
    assert.match(dashboardSource, new RegExp(`id="${id}"`));
  }
  assert.doesNotMatch(rawControllerSource, /method:\s*["'](?:POST|PATCH|DELETE)["']/);
  assert.doesNotMatch(rawControllerSource, /cancel|resolve|delete/i);
  assert.doesNotMatch(rawControllerSource, /raw_(?:prompt|result)|secret/i);
});
