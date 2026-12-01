import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const apiMock = dataModule("export const api = (...args) => globalThis.__researchApi?.(...args);");
const capabilitiesMock = dataModule(
  "export const dashboardRequestAllowed = (...args) => globalThis.__researchAllowed?.(...args) ?? true;",
);
const viewMock = dataModule(`
  export function closeResearchDetail() {}
  export function renderResearchDetail() {}
  export function renderResearchList() {}
  export function setResearchBusy() {}
  export function setResearchStatus() {}
`);
const uiMock = dataModule(`
  export function element(id) {
    return globalThis.document.getElementById(id);
  }
`);
const controllerSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/research-library.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./api.js"', JSON.stringify(apiMock))
  .replace('"./access-capabilities.js?v=20260916-todo-preview-1"', JSON.stringify(capabilitiesMock))
  .replace('"./research-library-view.js"', JSON.stringify(viewMock))
  .replace('"./ui.js"', JSON.stringify(uiMock));
const controller = await import(dataModule(controllerSource));

class FakeElement {
  constructor() {
    this.listeners = new Map();
    this.focused = false;
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) || [];
    callbacks.push(callback);
    this.listeners.set(type, callbacks);
  }

  dispatch(type) {
    for (const callback of this.listeners.get(type) || []) {
      callback({ preventDefault() {} });
    }
  }

  focus() {
    this.focused = true;
  }
}

function installDocument() {
  const nodes = new Map();
  for (const id of [
    "researchSearchForm",
    "researchRefreshButton",
    "researchList",
    "researchCloseDetailButton",
    "researchStartChatButton",
    "researchStartCloudButton",
    "cloudWorkflow",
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

test("owns only local Library navigation and never starts Public Research", () => {
  const nodes = installDocument();
  const calls = [];
  controller.initializeResearchLibrary({
    onOpenPanel(...args) {
      calls.push(args);
      return true;
    },
  });

  nodes.get("researchStartChatButton").dispatch("click");

  assert.deepEqual(calls, [["chat", { focus: true }]]);
  nodes.get("researchStartCloudButton").dispatch("click");
  assert.deepEqual(calls, [["chat", { focus: true }]]);
  assert.equal(nodes.get("cloudWorkflow").focused, false);
  assert.doesNotMatch(controllerSource, /\/orchestrator\/cloud/u);
});

test("a profile-blocked Library refresh skips the request and reports no failure", async (t) => {
  const calls = [];
  const failures = [];
  globalThis.__researchAllowed = (...args) => { calls.push(args); return false; };
  globalThis.__researchApi = () => assert.fail("Profile-blocked request reached API");
  t.after(() => {
    delete globalThis.__researchAllowed;
    delete globalThis.__researchApi;
  });
  const library = controller.initializeResearchLibrary({
    onFailure(error) { failures.push(error); },
  });
  assert.deepEqual(await library.refresh({ background: true }), []);
  assert.deepEqual(calls, [["/research-notes/search", { method: "POST" }]]);
  assert.deepEqual(failures, []);
});
