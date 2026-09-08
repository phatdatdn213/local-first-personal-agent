import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const apiMock = dataModule(`
  export async function api(path, options) {
    globalThis.__askCalls.push({ path, options });
    if (path === "/ask-my-knowledge/status") {
      return { enabled: true, workflow: "knowledge_answer" };
    }
    return {
      status: "answered",
      claims: [{ claim_id: "c1", source_references: ["k1"] }],
      sources: [{ source_id: "k1" }],
      limitations: []
    };
  }
`);
const viewMock = dataModule(`
  export function renderAskKnowledgeResult(value) { globalThis.__askRendered = value; }
  export function setAskKnowledgeBusy(value) { globalThis.__askBusy.push(value); }
  export function setAskKnowledgeEnabled(value) { globalThis.__askEnabled.push(value); }
  export function setAskKnowledgeStatus(message, kind) {
    globalThis.__askStatuses.push({ message, kind });
  }
`);
const uiMock = dataModule(`
  export function element(id) { return globalThis.document.getElementById(id); }
`);
const accessMock = dataModule(`
  export function dashboardRequestAllowed() {
    return globalThis.__askAnswerAllowed !== false;
  }
`);
const source = (
  await readFile(
    new URL("../../src/interfaces/static/js/ask-my-knowledge.js", import.meta.url),
    "utf8",
  )
)
  .replace('"./api.js"', JSON.stringify(apiMock))
  .replace(
    '"./access-capabilities.js?v=20260831-phase26-release-1"',
    JSON.stringify(accessMock),
  )
  .replace(
    '"./ask-my-knowledge-view.js?v=20260829-phase25-local-ai-2"',
    JSON.stringify(viewMock),
  )
  .replace('"./ui.js"', JSON.stringify(uiMock));
const controller = await import(dataModule(source));

function installDocument() {
  const nodes = new Map([
    ["askKnowledgeQuestion", { value: "  Vì sao không silent fallback?  " }],
    ["askKnowledgeMode", { value: "combined" }],
  ]);
  globalThis.document = {
    getElementById(id) {
      return nodes.get(id) || null;
    },
  };
}

test("checks qualification then sends one bounded local answer request", async () => {
  globalThis.__askCalls = [];
  globalThis.__askBusy = [];
  globalThis.__askEnabled = [];
  globalThis.__askStatuses = [];
  globalThis.__askAnswerAllowed = true;
  installDocument();

  const status = await controller.refreshAskKnowledgeStatus();
  const result = await controller.runAskMyKnowledge();

  assert.equal(status.enabled, true);
  assert.equal(result.status, "answered");
  assert.deepEqual(globalThis.__askCalls.map((call) => call.path), [
    "/ask-my-knowledge/status",
    "/ask-my-knowledge/answers",
  ]);
  assert.deepEqual(JSON.parse(globalThis.__askCalls[1].options.body), {
    question: "Vì sao không silent fallback?",
    mode: "combined",
  });
  assert.deepEqual(globalThis.__askBusy, [true, false]);
  assert.equal(globalThis.__askRendered.sources[0].source_id, "k1");
  assert.equal(globalThis.__askStatuses.at(-1).kind, "success");
});

test("remote status stays readable while Answer write remains disabled", async () => {
  globalThis.__askCalls = [];
  globalThis.__askBusy = [];
  globalThis.__askEnabled = [];
  globalThis.__askStatuses = [];
  globalThis.__askAnswerAllowed = false;
  installDocument();

  const status = await controller.refreshAskKnowledgeStatus();
  const result = await controller.runAskMyKnowledge();

  assert.equal(status.enabled, true);
  assert.equal(result, null);
  assert.deepEqual(globalThis.__askCalls.map((call) => call.path), [
    "/ask-my-knowledge/status",
  ]);
  assert.equal(globalThis.__askEnabled.at(-1), false);
  assert.match(globalThis.__askStatuses[0].message, /chỉ đọc trên iPhone/u);
});
