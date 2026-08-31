import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { loadApprovalRuntime } from "./approval-runtime-fixture.mjs";

const { createApprovalRuntime } = await loadApprovalRuntime();

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const chatSource = await readFile(
  new URL("../../src/interfaces/static/js/chat.js", import.meta.url),
  "utf8",
);
let fixtureSequence = 0;

function fakeElement() {
  return {
    attributes: new Map(),
    classList: { toggle() {} },
    disabled: false,
    hidden: false,
    innerHTML: "",
    listeners: new Map(),
    addEventListener(name, callback) { this.listeners.set(name, callback); },
    removeEventListener(name, callback) {
      if (this.listeners.get(name) === callback) this.listeners.delete(name);
    },
    contains() { return true; },
    focus() { this.focused = true; },
    setAttribute(name, value) { this.attributes.set(name, String(value)); },
    textContent: "",
    value: "",
  };
}

async function fixture(apiHandler) {
  fixtureSequence += 1;
  const fixtureKey = `__chatVoiceApprovalFixture${fixtureSequence}`;
  const elements = new Map();
  const requests = [];
  const state = {
    authBlocked: false,
    authRevision: 4,
    sessionId: "session-1",
  };
  const runtime = {
    async api(path, options = {}) {
      const request = { options, path };
      requests.push(request);
      return apiHandler(request, requests);
    },
    element(id) {
      if (!elements.has(id)) elements.set(id, fakeElement());
      return elements.get(id);
    },
    state,
  };
  globalThis[fixtureKey] = runtime;

  const mockUrl = dataModule(`
    const runtime = globalThis[${JSON.stringify(fixtureKey)}];
    export const state = runtime.state;
    export const api = (...args) => runtime.api(...args);
    export const element = (id) => runtime.element(id);
    export const pendingApprovalNotice = (count) => count + " hành động đang chờ bạn kiểm tra trong mục Hành động. Chưa có dữ liệu nào bị thay đổi.";
    export const isReadableAssistantResponse = () => false;
    export const handleApiFailure = () => false;
    export const showToast = () => {};
    export const getCurrentPanel = () => "chat";
    export const requestedSessionMode = () => "local_assistant";
    export const resetActiveSession = () => { runtime.state.sessionId = ""; };
    export const rememberActiveSession = (sessionId) => {
      if (sessionId) runtime.state.sessionId = String(sessionId);
    };
  `);

  let transformed = chatSource;
  for (const path of [
    "./api.js",
    "./approval-runtime.js",
    "./assistant-response-policy.js",
    "./auth.js",
    "./feedback.js",
    "./navigation.js",
    "./session.js",
    "./state.js",
    "./ui.js",
  ]) {
    transformed = transformed.replace(
      JSON.stringify(path),
      JSON.stringify(mockUrl),
    );
  }

  const previousDocument = globalThis.document;
  globalThis.document = {
    activeElement: null,
    getElementById(id) {
      return runtime.element(id);
    },
    querySelectorAll() {
      return [];
    },
    querySelector() {
      return null;
    },
  };
  const chat = await import(
    dataModule(`${transformed}\n// fixture ${fixtureSequence}`)
  );
  const approvalPort = createApprovalRuntime({
    apiRequest: (...args) => runtime.api(...args),
    currentState: state,
    documentRef: globalThis.document,
    failureHandler: () => false,
    onAssistantResponse() {},
    reloadAll: async () => {},
    rememberSession(sessionId) {
      if (sessionId) state.sessionId = String(sessionId);
    },
    resetSession() {
      state.sessionId = "";
    },
    toast() {},
  });
  chat.initializeChat({
    approvalPort,
    reloadAll: async () => {},
  });

  return {
    approvalPort,
    chat,
    elements,
    requests,
    restore() {
      approvalPort.destroy();
      globalThis.document = previousDocument;
      delete globalThis[fixtureKey];
    },
  };
}

function pendingApproval(id) {
  return {
    allow_always: false,
    id,
    presentation: { can_approve: true },
  };
}

function stagedResponse(id) {
  return {
    finished: false,
    pending_approvals: [pendingApproval(id)],
    response: "Đang chờ duyệt.",
    session_id: "session-1",
    session_mode: "local_assistant",
  };
}

test("voice staging stops before chat when an older approval exists", async () => {
  const view = await fixture(async ({ path }) => {
    assert.equal(path, "/approvals");
    return [pendingApproval("action-old")];
  });
  try {
    const result = await view.chat.queueAgentCommand(
      "add_todo title=\"mua sữa\"",
      { voice: true },
    );

    assert.deepEqual(result, {
      reason: "pending_approval_exists",
      submitted: false,
    });
    assert.deepEqual(
      view.requests.map(({ path }) => path),
      ["/approvals"],
    );
  } finally {
    view.restore();
  }
});

test("Assistant empty CTA only focuses the existing textbox", async () => {
  const view = await fixture(async ({ path }) => {
    assert.fail(`Unexpected request from empty CTA: ${path}`);
  });
  try {
    const input = view.elements.get("chatInput");
    view.elements.set("sessionMode", fakeElement());
    const mode = view.elements.get("sessionMode");
    mode.value = "local_assistant";
    view.elements.get("chatEmptyAction").listeners.get("click")();

    assert.equal(input.focused, true);
    assert.equal(mode.value, "local_assistant");
    assert.deepEqual(view.requests, []);
  } finally {
    view.restore();
  }
});

test("voice approval is bound to one ID and can only approve once", async () => {
  let approvalReads = 0;
  const view = await fixture(async ({ options, path }) => {
    if (path === "/approvals") {
      approvalReads += 1;
      return approvalReads === 1 ? [] : [pendingApproval("action/new")];
    }
    if (path === "/chat") return stagedResponse("action/new");
    if (path === "/approvals/action%2Fnew/approve") {
      return {
        finished: true,
        pending_approvals: [],
        response: "Đã thêm việc mua sữa.",
        session_id: "session-1",
        session_mode: "local_assistant",
      };
    }
    assert.fail(`Unexpected request: ${path} ${options.method || "GET"}`);
  });
  try {
    const staged = await view.chat.queueAgentCommand(
      "add_todo title=\"mua sữa\"",
      { voice: true },
    );
    assert.equal(staged.submitted, true);
    assert.equal(staged.pendingApprovalCreated, true);
    assert.ok(staged.voiceApproval);

    assert.deepEqual(await staged.voiceApproval.decide("always"), {
      reason: "invalid_voice_decision",
      resolved: false,
    });
    assert.deepEqual(await staged.voiceApproval.decide("once"), {
      decision: "once",
      message: "Đã thêm việc mua sữa.",
      resolved: true,
    });
    const approveRequests = view.requests.filter(({ path }) =>
      path.endsWith("/approve")
    );
    assert.equal(approveRequests.length, 1);
    assert.equal(
      approveRequests[0].path,
      "/approvals/action%2Fnew/approve",
    );
    assert.deepEqual(JSON.parse(approveRequests[0].options.body), {
      always_allow: false,
    });

    assert.deepEqual(await staged.voiceApproval.decide("once"), {
      reason: "already_decided",
      resolved: false,
    });
    assert.equal(
      view.requests.filter(({ path }) => path.endsWith("/approve")).length,
      1,
    );
  } finally {
    view.restore();
  }
});

test("voice approval fails closed if the bound pending ID changed", async () => {
  let approvalReads = 0;
  const view = await fixture(async ({ path }) => {
    if (path === "/approvals") {
      approvalReads += 1;
      return approvalReads === 1 ? [] : [pendingApproval("action-other")];
    }
    if (path === "/chat") return stagedResponse("action-new");
    assert.fail(`Unexpected mutating request: ${path}`);
  });
  try {
    const staged = await view.chat.queueAgentCommand("add_todo title=test", {
      voice: true,
    });
    assert.deepEqual(await staged.voiceApproval.decide("once"), {
      reason: "approval_changed",
      resolved: false,
    });
    assert.equal(
      view.requests.some(({ path }) => path.endsWith("/approve")),
      false,
    );
  } finally {
    view.restore();
  }
});

test("voice rejection targets the bound ID without an approval grant body", async () => {
  let approvalReads = 0;
  const view = await fixture(async ({ path }) => {
    if (path === "/approvals") {
      approvalReads += 1;
      return approvalReads === 1 ? [] : [pendingApproval("action-new")];
    }
    if (path === "/chat") return stagedResponse("action-new");
    if (path === "/approvals/action-new/reject") {
      return {
        finished: true,
        pending_approvals: [],
        response: "Đã từ chối thêm việc; không có thay đổi nào được thực hiện.",
        session_id: "session-1",
        session_mode: "local_assistant",
      };
    }
    assert.fail(`Unexpected request: ${path}`);
  });
  try {
    const staged = await view.chat.queueAgentCommand("add_todo title=test", {
      voice: true,
    });
    const result = await staged.voiceApproval.decide("reject");

    assert.equal(result.resolved, true);
    assert.equal(result.decision, "reject");
    const reject = view.requests.find(({ path }) => path.endsWith("/reject"));
    assert.equal(reject.path, "/approvals/action-new/reject");
    assert.equal(reject.options.method, "POST");
    assert.equal(reject.options.body, undefined);
    assert.equal(
      view.requests.some(({ path }) => path.endsWith("/approve")),
      false,
    );
  } finally {
    view.restore();
  }
});

test("an ambiguous approval failure is not retried with the same speech", async () => {
  let approvalReads = 0;
  const view = await fixture(async ({ path }) => {
    if (path === "/approvals") {
      approvalReads += 1;
      return approvalReads === 1 ? [] : [pendingApproval("action-new")];
    }
    if (path === "/chat") return stagedResponse("action-new");
    if (path === "/approvals/action-new/approve") {
      throw new Error("connection lost after the server received the POST");
    }
    assert.fail(`Unexpected request: ${path}`);
  });
  try {
    const staged = await view.chat.queueAgentCommand("add_todo title=test", {
      voice: true,
    });
    assert.deepEqual(await staged.voiceApproval.decide("once"), {
      reason: "request_failed",
      resolved: false,
    });
    assert.deepEqual(await staged.voiceApproval.decide("once"), {
      reason: "already_decided",
      resolved: false,
    });
    assert.equal(
      view.requests.filter(({ path }) => path.endsWith("/approve")).length,
      1,
    );
  } finally {
    view.restore();
  }
});
