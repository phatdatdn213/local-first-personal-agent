import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const calls = [];
const apiMock = dataModule(`
  export async function api(path, options) {
    globalThis.__knowledgeCalls.push({ path, options });
    return {
      status: "partial",
      items: [{ title: "local" }],
      lanes: {
        literal: { status: "completed", result_count: 1 },
        semantic_memory: {
          status: "failed",
          result_count: 0,
          error_code: "semantic_memory_failed"
        }
      },
      truncated: false
    };
  }
`);
const viewMock = dataModule(`
  export function renderKnowledgeSearchLanes(value) {
    globalThis.__knowledgeRenderedLanes = value;
  }
  export function renderKnowledgeSearchResults(value) {
    globalThis.__knowledgeRenderedItems = value;
    return Array.isArray(value) ? value.length : 0;
  }
  export function setKnowledgeSearchBusy(value) {
    globalThis.__knowledgeBusy.push(value);
  }
  export function setKnowledgeSearchStatus(message, kind) {
    globalThis.__knowledgeStatuses.push({ message, kind });
  }
`);
const uiMock = dataModule(`
  export function element(id) {
    return globalThis.document.getElementById(id);
  }
`);
const controllerSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/knowledge-search.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./api.js"', JSON.stringify(apiMock))
  .replace('"./knowledge-search-view.js"', JSON.stringify(viewMock))
  .replace('"./ui.js"', JSON.stringify(uiMock));
const controller = await import(dataModule(controllerSource));

function installDocument() {
  const nodes = new Map([
    ["knowledgeSearchQuery", { value: "  phase 3 query  " }],
    ["knowledgeSearchMode", { value: "combined" }],
  ]);
  globalThis.document = {
    getElementById(id) {
      return nodes.get(id) || null;
    },
  };
}

test("sends one explicit mode and surfaces partial lane status", async () => {
  globalThis.__knowledgeCalls = calls;
  globalThis.__knowledgeBusy = [];
  globalThis.__knowledgeStatuses = [];
  installDocument();

  await controller.runKnowledgeSearch();

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, "/knowledge-search");
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    query: "phase 3 query",
    mode: "combined",
    max_results: 20,
  });
  assert.deepEqual(globalThis.__knowledgeBusy, [true, false]);
  assert.equal(globalThis.__knowledgeStatuses.at(-1).kind, "warning");
  assert.equal(globalThis.__knowledgeRenderedItems[0].title, "local");
  assert.equal(
    globalThis.__knowledgeRenderedLanes.semantic_memory.error_code,
    "semantic_memory_failed",
  );
});
