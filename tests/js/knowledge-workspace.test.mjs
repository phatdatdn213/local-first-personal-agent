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
    "../../src/interfaces/static/js/knowledge-workspace.js",
    import.meta.url,
  ),
  "utf8",
);
source = source
  .replace(
    '"./ask-my-knowledge.js?v=20260916-todo-preview-1"',
    stub(`
      export function initializeAskMyKnowledge() {
        globalThis.__knowledgeWorkspace.answerInitializations += 1;
        return Object.freeze({
          refreshStatus() {
            globalThis.__knowledgeWorkspace.answerRefreshes += 1;
            return Promise.reject(new Error("Answer disabled"));
          },
        });
      }
    `),
  )
  .replace(
    '"./knowledge-search.js"',
    stub(`
      export function initializeKnowledgeSearch() {
        globalThis.__knowledgeWorkspace.searchInitializations += 1;
        return Object.freeze({
          run() { globalThis.__knowledgeWorkspace.searchRuns += 1; },
        });
      }
    `),
  )
  .replace(
    '"./knowledge-workspace-view.js?v=20260901-ux-refresh-1"',
    stub(`
      export function createKnowledgeWorkspaceView() {
        return Object.freeze({
          initialize() { globalThis.__knowledgeWorkspace.viewInitializations += 1; },
          setPublicResearchAvailability(value) {
            globalThis.__knowledgeWorkspace.availability.push(value || {});
          },
          showSurface(value) { return value; },
        });
      }
    `),
  )
  .replace(
    '"./research-library.js"',
    stub(`
      export function initializeResearchLibrary() {
        globalThis.__knowledgeWorkspace.libraryInitializations += 1;
        return Object.freeze({
          refresh() { globalThis.__knowledgeWorkspace.libraryRefreshes += 1; },
        });
      }
    `),
  )
  .replace(
    '"./specialist-execution-channel.js"',
    JSON.stringify(dataModule(channelSource)),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.__knowledgeWorkspace.nodes.get(id);"),
  );
const workspace = await import(dataModule(source));

class FakeElement {
  constructor() {
    this.focused = false;
    this.listeners = new Map();
    this.value = "";
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  dispatch(type) {
    this.listeners.get(type)?.();
  }

  dispatchEvent() {}

  focus() {
    this.focused = true;
  }
}

test("keeps Search independent when Answer is disabled and Cloud is unavailable", async () => {
  const nodes = new Map([
    ["researchStartCloudButton", new FakeElement()],
    ["cloudWorkflow", new FakeElement()],
  ]);
  let availabilitySubscriber = null;
  const opened = [];
  globalThis.__knowledgeWorkspace = {
    answerInitializations: 0,
    answerRefreshes: 0,
    availability: [],
    libraryInitializations: 0,
    libraryRefreshes: 0,
    nodes,
    searchInitializations: 0,
    searchRuns: 0,
    viewInitializations: 0,
  };

  const controller = workspace.initializeKnowledgeWorkspace({
    onOpenPanel(panel) {
      opened.push(panel);
      return true;
    },
    subscribeSpecialistAvailability(subscriber) {
      availabilitySubscriber = subscriber;
      subscriber({
        apiAvailable: true,
        localAvailable: true,
        localWorkflows: [],
        manualAvailable: false,
      });
    },
  });

  assert.equal(globalThis.__knowledgeWorkspace.searchInitializations, 1);
  assert.equal(globalThis.__knowledgeWorkspace.answerInitializations, 1);
  assert.equal(globalThis.__knowledgeWorkspace.libraryInitializations, 1);
  controller.runSearch();
  assert.equal(globalThis.__knowledgeWorkspace.searchRuns, 1);
  await assert.rejects(controller.refreshAnswerStatus(), /Answer disabled/u);
  controller.runSearch();
  assert.equal(globalThis.__knowledgeWorkspace.searchRuns, 2);

  nodes.get("researchStartCloudButton").dispatch("click");
  assert.deepEqual(opened, []);
  availabilitySubscriber({
    apiAvailable: true,
    localAvailable: false,
    localWorkflows: [],
    manualAvailable: true,
  });
  nodes.get("researchStartCloudButton").dispatch("click");
  assert.deepEqual(opened, ["cloud-handoff"]);
  assert.equal(nodes.get("cloudWorkflow").value, "public_research");
  assert.equal(nodes.get("cloudWorkflow").focused, true);
  assert.doesNotMatch(source, /\bapi\(|fetch\(|https?:\/\//u);
});
