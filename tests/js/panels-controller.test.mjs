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
const actionsUrl = moduleUrl(
  await readFile(
    new URL("../../src/interfaces/static/js/resource-actions.js", import.meta.url),
    "utf8",
  ),
);
const requestStub = moduleUrl(`
  export const fetchCalendarEvents = () => [];
  export const fetchMemories = () => [];
  export const fetchNote = () => ({});
  export const fetchNotes = () => [];
  export const fetchVaultHealth = () => ({});
  export const fetchProfile = () => ({});
  export const fetchScheduledTasks = () => [];
  export const stageCalendarAction = async () => ({});
`);
const viewStub = moduleUrl(`
  export const renderCalendarEvents = () => {};
  export const renderMemories = () => {};
  export const renderNotes = () => {};
  export const renderVaultHealth = () => {};
  export const renderProfile = () => {};
  export const renderScheduledTasks = () => {};
`);
const uiStub = moduleUrl(
  "export const element = (id) => globalThis.document.getElementById(id);",
);
const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/panels.js", import.meta.url),
  "utf8",
);
const source = rawSource
  .replace('"./features/resources/requests.js?v=20260902-hybrid-storage-1"', JSON.stringify(requestStub))
  .replace('"./panel-loader.js"', JSON.stringify(loaderUrl))
  .replace('"./panel-view.js?v=20260916-todo-preview-1"', JSON.stringify(viewStub))
  .replace('"./resource-actions.js"', JSON.stringify(actionsUrl))
  .replace('"./refresh-guard.js"', JSON.stringify(moduleUrl(await readFile(
    new URL("../../src/interfaces/static/js/refresh-guard.js", import.meta.url),
    "utf8",
  ))))
  .replace(
    '"./access-capabilities.js?v=20260916-todo-preview-1"',
    JSON.stringify(moduleUrl(`
      export const currentAccessCapabilities = () => globalThis.__panelCapabilities ?? null;
      export const dashboardRequestAllowed = (path, options = {}) =>
        globalThis.__panelRequestAllowed?.(path, options) ?? true;
    `)),
  )
  .replace('"./ui.js"', JSON.stringify(uiStub));
const boundSource = source.replace(
  '"./api.js?v=20260916-todo-preview-1"',
  JSON.stringify(moduleUrl("export const api = async () => ({});")),
);
const panels = await import(moduleUrl(boundSource));

class FakeElement {
  constructor() {
    this.attributes = new Map();
    this.dataset = {};
    this.listeners = new Map();
    this.rendered = "existing";
    this.textContent = "";
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }
  contains() { return true; }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); }
}

function fixture(...ids) {
  const nodes = new Map([...new Set([...ids, "remoteCalendarTimezone"])].map((id) => [id, new FakeElement()]));
  return {
    nodes,
    elementById(id) {
      const node = nodes.get(id);
      if (!node) throw new Error(`missing ${id}`);
      return node;
    },
  };
}

test("Profile and Memories recheck access after mount without reporting a load failure", async (t) => {
  t.after(() => delete globalThis.__panelRequestAllowed);
  let allowed = true;
  globalThis.__panelRequestAllowed = () => allowed;
  for (const [name, target, status, create] of [
    ["profile", "profile-content", "profileLoadStatus", panels.createProfilePanelController],
    ["memories", "memories-list", "memoriesLoadStatus", panels.createMemoriesPanelController],
  ]) {
    allowed = true;
    const view = fixture(name, target, status);
    let requests = 0;
    let failures = 0;
    const controller = create({
      elementById: view.elementById,
      onFailure() { failures += 1; },
      requests: { [name]() { requests += 1; return Promise.resolve({}); } },
      presenters: { [name](container, value) { container.rendered = value; } },
    });
    controller.initialize();
    allowed = false;
    assert.deepEqual((await controller.refresh()).failures, []);
    assert.equal(requests, 0);
    assert.equal(failures, 0);
    assert.equal(view.nodes.get(target).rendered, name === "memories" ? null : "existing");
    assert.match(view.nodes.get(status).textContent, name === "memories" ? /trực tiếp trên Mac/u : /Quyền truy cập hiện tại/u);
    allowed = true;
    await controller.refresh();
    assert.equal(requests, 1);
  }
});

test("Calendar partial refresh keeps failed data and presents successful lane", async () => {
  const view = fixture(
    "calendar",
    "calendar-list",
    "scheduled-list",
    "calendarLoadStatus",
  );
  const expectedError = new Error("scheduled unavailable");
  const failures = [];
  const calls = [];
  const controller = panels.createCalendarPanelController({
    elementById: view.elementById,
    onFailure: (error) => failures.push(error),
    requests: {
      async calendar() { calls.push("calendar"); return [{ id: 7 }]; },
      async scheduled() { calls.push("scheduled"); throw expectedError; },
    },
    presenters: {
      calendar(target, value) { target.rendered = value; },
      scheduled(target, value) { target.rendered = value; },
    },
  });

  assert.equal(controller.initialize(), true);
  assert.equal(controller.initialize(), false);
  const outcome = await controller.refresh();

  assert.deepEqual(calls, ["calendar", "scheduled"]);
  assert.deepEqual(view.nodes.get("calendar-list").rendered, [{ id: 7 }]);
  assert.equal(view.nodes.get("scheduled-list").rendered, "existing");
  assert.equal(outcome.failures.length, 1);
  assert.deepEqual(failures, [expectedError]);
  assert.match(view.nodes.get("calendarLoadStatus").textContent, /dữ liệu cũ/u);
  assert.equal(view.nodes.get("calendarLoadStatus").dataset.kind, "warning");
  assert.equal(controller.destroy(), true);
  assert.equal(controller.destroy(), false);
});

test("Notes refresh deduplicates requests and resource action stays code-owned", async () => {
  const view = fixture("notes", "notes-vault-health", "notes-list", "notesLoadStatus", "notesSearch");
  const commands = [];
  let calls = 0;
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const controller = panels.createNotesPanelController({
    elementById: view.elementById,
    onCommand: async (command) => commands.push(command),
    requests: {
      async vault_health() { return { status: "healthy" }; },
      async notes() {
        calls += 1;
        await pending;
        return [];
      },
    },
    presenters: {
      vault_health(target, value) { target.rendered = value; },
      notes(target, value) { target.rendered = value; },
    },
  });
  controller.initialize();

  const first = controller.refresh({ background: true });
  const second = controller.refresh({ background: true });
  assert.equal(first, second);
  assert.equal(calls, 1);
  release();
  await first;

  const button = {
    dataset: { resourceAction: "delete_note", resourceId: "9" },
    disabled: false,
  };
  view.nodes.get("notes").listeners.get("click")({
    target: { closest: () => button },
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(commands, ["delete_note #9"]);
  assert.equal(button.disabled, false);

  controller.destroy();
  assert.equal(view.nodes.get("notes").listeners.size, 0);
});

test("Calendar deletion remains an exact Agent command instead of a direct write", async () => {
  const view = fixture(
    "calendar",
    "calendar-list",
    "scheduled-list",
    "calendarLoadStatus",
  );
  const commands = [];
  const controller = panels.createCalendarPanelController({
    elementById: view.elementById,
    onCommand: async (command) => commands.push(command),
    requests: {
      async calendar() { return []; },
      async scheduled() { return []; },
    },
    presenters: {
      calendar() {},
      scheduled() {},
    },
  });
  controller.initialize();
  const button = {
    dataset: { resourceAction: "delete_calendar_event", resourceId: "11" },
    disabled: false,
  };
  view.nodes.get("calendar").listeners.get("click")({
    target: { closest: () => button },
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(commands, ["delete_calendar_event #11"]);
  assert.doesNotMatch(rawSource, /\b(?:api|fetch)\s*\(/u);
  controller.destroy();
});

test("read-only Calendar does not request scheduled tasks or expose mutation", async () => {
  const view = fixture("calendar", "calendar-list", "calendarLoadStatus");
  const calls = [];
  const presentations = [];
  const controller = panels.createCalendarPanelController({
    elementById: view.elementById,
    readOnly: true,
    requests: {
      async calendar() { calls.push("calendar"); return [{ id: 1 }]; },
      async scheduled() { calls.push("scheduled"); return []; },
    },
    presenters: {
      calendar(target, value, allowMutations) {
        presentations.push({ allowMutations, value });
      },
      scheduled() {},
    },
  });
  controller.initialize();
  await controller.refresh();
  assert.deepEqual(calls, ["calendar"]);
  assert.equal(presentations[0].allowMutations, false);
  controller.destroy();
});

test("Calendar activates remote controls after capabilities arrive post-mount", async () => {
  const view = fixture(
    "calendar",
    "calendar-list",
    "scheduled-list",
    "calendarLoadStatus",
    "remoteCalendarCreateForm",
  );
  const calls = [];
  const presentations = [];
  globalThis.__panelCapabilities = null;
  globalThis.__panelRequestAllowed = () => true;
  const controller = panels.createCalendarPanelController({
    elementById: view.elementById,
    requests: {
      async calendar() { calls.push("calendar"); return [{ id: 1 }]; },
      async scheduled() { calls.push("scheduled"); return [{ id: 2 }]; },
    },
    presenters: {
      calendar(_target, _value, mutable) { presentations.push(mutable); },
      scheduled() {},
    },
  });

  controller.initialize();
  globalThis.__panelCapabilities = {
    remoteWriteCapabilities: { calendarLocal: true },
  };
  await controller.refresh();

  assert.deepEqual(calls, ["calendar", "scheduled"]);
  assert.deepEqual(presentations, ["remote"]);
  assert.equal(view.nodes.get("remoteCalendarCreateForm").hidden, false);
  assert.equal(
    view.nodes.get("remoteCalendarCreateForm").listeners.has("submit"),
    true,
  );
  controller.destroy();
  delete globalThis.__panelCapabilities;
  delete globalThis.__panelRequestAllowed;
});

test("generic panel module exposes controllers without legacy singleton loaders", () => {
  assert.equal(typeof panels.createCalendarPanelController, "function");
  assert.equal(typeof panels.createNotesPanelController, "function");
  assert.equal(typeof panels.initializePanels, "undefined");
  assert.equal(typeof panels.loadDashboardPanels, "undefined");
});

test("Calendar input uses configured zone including aliases, and rejects DST ambiguity", () => {
  assert.equal(panels.calendarTimestamp('2026-09-16T09:00', 'Asia/Ho_Chi_Minh'), '2026-09-16T02:00:00.000Z');
  assert.equal(panels.calendarTimestamp('2026-09-16T09:00', 'Asia/Saigon'), '2026-09-16T02:00:00.000Z');
  assert.equal(panels.calendarTimestamp('2026-09-16T09:00', 'UTC'), '2026-09-16T09:00:00.000Z');
  assert.throws(() => panels.calendarTimestamp('2026-03-08T02:30', 'America/New_York'), /không tồn tại/);
  assert.throws(() => panels.calendarTimestamp('2026-11-01T01:30', 'America/New_York'), /bị trùng/);
});
