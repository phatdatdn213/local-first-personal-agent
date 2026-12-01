import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const loaderUrl = moduleUrl(
  await readFile(
    new URL("../../src/interfaces/static/js/panel-loader.js", import.meta.url),
    "utf8",
  ),
);
const requestsUrl = moduleUrl(
  "export const fetchMorningBriefingItems = () => [];",
);
const viewUrl = moduleUrl(
  "export const renderMorningBriefings = (items) => JSON.stringify(items);",
);
const uiUrl = moduleUrl(
  "export const element = (id) => globalThis.document.getElementById(id);",
);
const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/morning-briefings.js", import.meta.url),
  "utf8",
);
const source = rawSource
  .replace(
    '"./features/morning-briefings/requests.js"',
    JSON.stringify(requestsUrl),
  )
  .replace('"./morning-briefing-view.js"', JSON.stringify(viewUrl))
  .replace('"./panel-loader.js"', JSON.stringify(loaderUrl))
  .replace('"./ui.js"', JSON.stringify(uiUrl));
const briefings = await import(moduleUrl(source));

class FakeElement {
  constructor() {
    this.attributes = new Map();
    this.dataset = {};
    this.disabled = false;
    this.innerHTML = "existing briefing";
    this.listeners = new Map();
    this.textContent = "";
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); }
}

function fixture() {
  const nodes = new Map([
    ["refreshMorningBriefingsButton", new FakeElement()],
    ["morningBriefingStatus", new FakeElement()],
    ["morningBriefingsList", new FakeElement()],
  ]);
  return {
    nodes,
    elementById(id) { return nodes.get(id); },
  };
}

test("Morning Briefing refresh preserves prior UI when optional request fails", async () => {
  const view = fixture();
  const expectedError = new Error("briefing unavailable");
  const failures = [];
  let fail = false;
  let calls = 0;
  const controller = briefings.createMorningBriefingsController({
    elementById: view.elementById,
    onFailure: (error) => failures.push(error),
    renderer: (items) => `rendered:${items.length}`,
    async request() {
      calls += 1;
      if (fail) throw expectedError;
      return [{ local_date: "2026-08-14" }];
    },
  });

  assert.equal(controller.initialize(), true);
  assert.equal(controller.initialize(), false);
  await controller.refresh();
  assert.equal(view.nodes.get("morningBriefingsList").innerHTML, "rendered:1");
  assert.equal(view.nodes.get("morningBriefingStatus").textContent, "Đã tải bản tin.");

  fail = true;
  const outcome = await controller.refresh({ background: true });
  assert.equal(calls, 2);
  assert.equal(view.nodes.get("morningBriefingsList").innerHTML, "rendered:1");
  assert.equal(outcome.failures.length, 1);
  assert.deepEqual(failures, [expectedError]);
  assert.match(view.nodes.get("morningBriefingStatus").textContent, /dữ liệu cũ/u);
  assert.equal(view.nodes.get("morningBriefingStatus").dataset.kind, "warning");

  assert.equal(controller.destroy(), true);
  assert.equal(controller.destroy(), false);
  assert.equal(view.nodes.get("refreshMorningBriefingsButton").listeners.size, 0);
});

test("Morning Briefing concurrent and button refreshes never duplicate a request", async () => {
  const view = fixture();
  let calls = 0;
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const controller = briefings.createMorningBriefingsController({
    elementById: view.elementById,
    async request() {
      calls += 1;
      await pending;
      return [];
    },
  });
  controller.initialize();

  const first = controller.refresh();
  const second = controller.refresh();
  assert.equal(first, second);
  assert.equal(calls, 1);
  view.nodes.get("refreshMorningBriefingsButton").listeners.get("click")();
  assert.equal(calls, 1);
  release();
  await first;
});

test("Morning Briefing exposes only its lifecycle controller factory", () => {
  assert.equal(typeof briefings.createMorningBriefingsController, "function");
  assert.equal(typeof briefings.loadMorningBriefings, "undefined");
  assert.equal(typeof briefings.initializeMorningBriefings, "undefined");
});
