import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/inbox.js", import.meta.url),
  "utf8",
);
const rawRequestsSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/inbox/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const source = rawSource
  .replace(
    '"./features/inbox/requests.js"',
    stub(`
      export const fetchInboxPage = (...args) => globalThis.__inboxTest.requests.fetchPage(...args);
      export const fetchInboxProjects = (...args) => globalThis.__inboxTest.requests.fetchProjects(...args);
      export const fetchInboxSchema = (...args) => globalThis.__inboxTest.requests.fetchSchema(...args);
      export const stageInboxAction = (...args) => globalThis.__inboxTest.requests.stageAction(...args);
    `),
  )
  .replace(
    '"./refresh-guard.js"',
    stub("export const hasDirtyOrFocusedInput = () => globalThis.__inboxTest.dirty === true;"),
  )
  .replace(
    '"./access-capabilities.js?v=20260831-phase26-release-1"',
    stub(`
      export const currentAccessCapabilities = () => globalThis.__inboxTest.capabilities || null;
      export const dashboardRequestAllowed = (...args) =>
        globalThis.__inboxTest.requestAllowed ? globalThis.__inboxTest.requestAllowed(...args) : true;
    `),
  )
  .replace(
    '"./inbox-view.js?v=20260901-ux-refresh-1"',
    stub(`
      export const renderInboxPage = (...args) => {
        globalThis.__inboxTest.pages.push(args);
        return { hasMore: false };
      };
      export const hideInboxEmptyState = () => {
        globalThis.__inboxTest.emptyHidden = (globalThis.__inboxTest.emptyHidden || 0) + 1;
      };
      export const setInboxPermissions = (value) => globalThis.__inboxTest.enabled.push(value);
    `),
  )
  .replace(
    '"./session.js"',
    stub("export const rememberActiveSession = (...args) => globalThis.__inboxTest.sessions.push(args);"),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.document.getElementById(id);"),
  );
const inbox = await import(dataModule(source));

const approvalPort = {
  render(items) {
    globalThis.__inboxTest.approvals.push(items);
  },
};

class FakeElement {
  constructor() {
    this.dataset = {};
    this.disabled = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  contains() { return false; }
  querySelectorAll() { return []; }
  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }
}

function installDocument() {
  const ids = [
    "inboxStatus", "inboxCaptureForm", "inboxInputType", "inboxCaptureContent",
    "refreshInboxButton", "inboxStateFilter", "inboxPreviousButton", "inboxNextButton",
    "inboxList", "inbox",
  ];
  const nodes = new Map(ids.map((id) => [id, new FakeElement()]));
  globalThis.document = {
    activeElement: null,
    getElementById(id) { return nodes.get(id); },
  };
  return nodes;
}

test("capture creates one exact approval preview and never calls model endpoints", async () => {
  const nodes = installDocument();
  const calls = [];
  globalThis.__inboxTest = {
    dirty: false,
    requests: {
      async fetchSchema() {
        calls.push({ request: "schema" });
        return { ready: true };
      },
      async fetchPage(options) {
        calls.push({ request: "page", options });
        return { items: [], offset: 0, has_more: false };
      },
      async fetchProjects() {
        calls.push({ request: "projects" });
        return { items: [] };
      },
      async stageAction(payload) {
        calls.push({ request: "action", payload });
        return { session_id: "session-10", pending_approval: { id: "approval-10" } };
      },
    },
    approvals: [],
    enabled: [],
    pages: [],
    sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), true);
  nodes.get("inboxInputType").value = "voice_transcript";
  nodes.get("inboxCaptureContent").value = "Synthetic voice transcript";
  nodes.get("inboxCaptureForm").listeners.get("submit")({ preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));
  const request = calls.find((call) => call.request === "action");
  assert.deepEqual(request.payload, {
    action: "capture_inbox_item",
    input_type: "voice_transcript",
    content: "Synthetic voice transcript",
  });
  assert.deepEqual(globalThis.__inboxTest.sessions, [["session-10", "local_assistant"]]);
  assert.equal(globalThis.__inboxTest.approvals[0][0].id, "approval-10");
  assert.doesNotMatch(
    `${rawSource}\n${rawRequestsSource}`,
    /api\(["']\/(?:chat|orchestrator\/cloud)|ollama|clipboard|filesystem/iu,
  );
});

test("dashboard declares explicit voice capture, no file capture, and wires Inbox", async () => {
  const [dashboard, app, inboxView] = await Promise.all([
    readFile(new URL("../../src/interfaces/static/dashboard.html", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/app.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/inbox-view.js", import.meta.url), "utf8"),
  ]);
  assert.match(dashboard, /id="inbox"[^>]*data-feature-mount="inbox"/u);
  assert.match(inboxView, /"voice_transcript"/u);
  assert.match(inboxView, /content\.dataset\.speechInput = "true"/u);
  assert.doesNotMatch(inboxView, /type\s*=\s*["']file["']/iu);
  assert.match(app, /createInboxFeature/u);
  assert.doesNotMatch(rawSource, /from\s+["']\.\/chat\.js["']/u);
  assert.equal((rawRequestsSource.match(/method:\s*"POST"/gu) || []).length, 1);
});

test("remote Inbox capture never fetches Projects or stages conversion controls", async () => {
  const nodes = installDocument();
  const calls = [];
  globalThis.__inboxTest = {
    capabilities: { remoteWriteCapabilities: { inboxCapture: true } },
    requestAllowed(path, options = {}) {
      const method = options.method || "GET";
      return method === "GET" || (path === "/inbox/actions" && method === "POST");
    },
    dirty: false,
    requests: {
      async fetchSchema() { calls.push("schema"); return { ready: true }; },
      async fetchPage() { calls.push("page"); return { items: [], offset: 0, has_more: false }; },
      async fetchProjects() { calls.push("projects"); throw new Error("must not happen"); },
      async stageAction(payload) { calls.push(payload); return { session_id: "remote-inbox-session-x", pending_approval: { id: "remote-inbox-action-x" } }; },
    },
    approvals: [], enabled: [], pages: [], sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), true);
  assert.deepEqual(calls, ["schema", "page"]);
  assert.equal(globalThis.__inboxTest.pages[0][3].remoteInbox, true);

  nodes.get("inboxInputType").value = "voice_transcript";
  nodes.get("inboxCaptureContent").value = "Synthetic remote capture";
  nodes.get("inboxCaptureForm").listeners.get("submit")({ preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(calls[2], {
    action: "capture_inbox_item",
    input_type: "text",
    content: "Synthetic remote capture",
  });
  assert.equal(await controller.stageAction({ action: "review_inbox_item", item_id: 1 }), false);
  assert.equal(calls.length, 3);
});

test("remote Inbox triage stages only review, archive, and Todo without Projects", async () => {
  installDocument();
  const staged = [];
  globalThis.__inboxTest = {
    capabilities: {
      remoteWriteCapabilities: {
        inboxCapture: true,
        inboxTriage: true,
        inboxToTodo: true,
        inboxToNote: false,
        inboxToProject: false,
      },
    },
    requestAllowed(path, options = {}) {
      return (options.method || "GET") === "GET" || path === "/inbox/actions";
    },
    dirty: false,
    requests: {
      async fetchSchema() { return { ready: true }; },
      async fetchPage() { return { items: [], offset: 0, has_more: false }; },
      async fetchProjects() { throw new Error("Projects must not be requested"); },
      async stageAction(payload) {
        staged.push(payload);
        return {
          session_id: `remote-inbox-session-${staged.length}`,
          pending_approval: { id: `remote-inbox-action-${staged.length}` },
        };
      },
    },
    approvals: [], enabled: [], pages: [], sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), true);
  assert.deepEqual(globalThis.__inboxTest.pages[0][1], []);
  assert.deepEqual(globalThis.__inboxTest.pages[0][3], {
    guidedEmpty: true,
    remoteInbox: true,
    triageEnabled: true,
    todoEnabled: true,
    noteEnabled: false,
    projectEnabled: false,
  });
  assert.equal(await controller.stageAction({ action: "review_inbox_item", item_id: 4 }), true);
  assert.equal(await controller.stageAction({ action: "archive_inbox_item", item_id: 5 }), true);
  assert.equal(await controller.stageAction({
    action: "convert_inbox_to_todo",
    item_id: 4,
    title: "Synthetic Todo",
    due_at: "2026-09-30",
  }), true);
  assert.equal(await controller.stageAction({
    action: "convert_inbox_to_note",
    item_id: 4,
    title: "Blocked Note",
  }), false);
  assert.deepEqual(staged.map((payload) => payload.action), [
    "review_inbox_item",
    "archive_inbox_item",
    "convert_inbox_to_todo",
  ]);
});

test("Phase 22 renders and stages only capability-backed Note and Project conversions", async () => {
  installDocument();
  const staged = [];
  let projectReads = 0;
  globalThis.__inboxTest = {
    capabilities: {
      remoteWriteCapabilities: {
        inboxCapture: true,
        inboxTriage: true,
        inboxToTodo: true,
        inboxToNote: true,
        inboxToProject: true,
      },
    },
    requestAllowed(path, options = {}) {
      return (options.method || "GET") === "GET" || path === "/inbox/actions";
    },
    dirty: false,
    requests: {
      async fetchSchema() { return { ready: true }; },
      async fetchPage() { return { items: [], offset: 0, has_more: false }; },
      async fetchProjects() {
        projectReads += 1;
        return { items: [{ id: 9, title: "Synthetic", status: "active" }] };
      },
      async stageAction(payload) {
        staged.push(payload);
        return {
          session_id: `remote-inbox-session-${staged.length}`,
          pending_approval: { id: `remote-inbox-action-${staged.length}` },
        };
      },
    },
    approvals: [], enabled: [], pages: [], sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), true);
  assert.equal(projectReads, 1);
  assert.deepEqual(globalThis.__inboxTest.pages[0][3], {
    guidedEmpty: true,
    remoteInbox: true,
    triageEnabled: true,
    todoEnabled: true,
    noteEnabled: true,
    projectEnabled: true,
  });
  assert.equal(await controller.stageAction({
    action: "convert_inbox_to_note", item_id: 4, title: "Knowledge",
  }), true);
  assert.equal(await controller.stageAction({
    action: "link_inbox_to_project", item_id: 5, project_id: 9,
  }), true);
  assert.deepEqual(staged.map((payload) => payload.action), [
    "convert_inbox_to_note",
    "link_inbox_to_project",
  ]);
});

test("background refresh preserves a dirty Inbox draft without requests", async () => {
  const nodes = installDocument();
  const calls = [];
  nodes.get("inboxCaptureContent").value = "Draft must survive";
  globalThis.__inboxTest = {
    approvals: [],
    dirty: true,
    enabled: [],
    pages: [],
    requests: {
      async fetchPage() { calls.push("page"); },
      async fetchProjects() { calls.push("projects"); },
      async fetchSchema() { calls.push("schema"); },
      async stageAction() { calls.push("action"); },
    },
    sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();

  assert.equal(await controller.refresh({ background: true }), true);
  assert.deepEqual(calls, []);
  assert.equal(nodes.get("inboxCaptureContent").value, "Draft must survive");
  assert.match(nodes.get("inboxStatus").textContent, /giữ bản nháp/iu);
});

test("one in-flight conversion locks duplicate staging", async () => {
  installDocument();
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const payloads = [];
  globalThis.__inboxTest = {
    approvals: [],
    dirty: false,
    enabled: [],
    pages: [],
    requests: {
      async fetchPage() { return { items: [], offset: 0, has_more: false }; },
      async fetchProjects() { return { items: [] }; },
      async fetchSchema() { return { ready: true }; },
      async stageAction(payload) {
        payloads.push(payload);
        return pending;
      },
    },
    sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();
  const payload = {
    action: "convert_inbox_to_todo",
    item_id: 7,
    title: "Synthetic Todo",
  };

  const first = controller.stageAction(payload);
  assert.equal(await controller.stageAction(payload), false);
  assert.deepEqual(payloads, [payload]);
  release({ session_id: "session-11", pending_approval: { id: "approval-11" } });
  assert.equal(await first, true);
});

test("failed Inbox read hides guided empty and does not stage a write", async () => {
  installDocument();
  const calls = [];
  globalThis.__inboxTest = {
    approvals: [], dirty: false, emptyHidden: 0, enabled: [], pages: [],
    requests: {
      async fetchSchema() { calls.push("schema"); throw new Error("offline"); },
      async fetchPage() { calls.push("page"); },
      async fetchProjects() { calls.push("projects"); },
      async stageAction() { calls.push("write"); },
    },
    sessions: [],
  };
  const controller = inbox.createInboxController({ approvalPort });
  controller.initialize();

  assert.equal(await controller.refresh(), false);
  assert.deepEqual(calls, ["schema"]);
  assert.equal(globalThis.__inboxTest.emptyHidden, 1);
  assert.equal(globalThis.__inboxTest.pages.length, 0);
});
