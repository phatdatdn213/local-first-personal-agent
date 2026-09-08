import assert from "node:assert/strict";
import test from "node:test";

import { loadApprovalRuntime } from "./approval-runtime-fixture.mjs";

const { createApprovalRuntime } = await loadApprovalRuntime();

class FakeElement {
  constructor() {
    this.attributes = new Map();
    this.classList = { toggle() {} };
    this.disabled = false;
    this.focused = false;
    this.hidden = false;
    this.innerHTML = "";
    this.listeners = new Map();
    this.textContent = "";
  }

  addEventListener(name, callback) {
    this.listeners.set(name, callback);
  }

  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }

  contains() {
    return true;
  }

  focus() {
    this.focused = true;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

function pendingApproval(id = "approval-1", allowAlways = false) {
  return {
    allow_always: allowAlways,
    id,
    presentation: {
      can_approve: true,
      description: "Thay đổi dữ liệu local đã chọn.",
      fields: [{ label: "Mục", value: "Synthetic" }],
      impact: "Dữ liệu lưu trên máy này sẽ được thay đổi.",
      title: "Hành động synthetic",
    },
  };
}

function fixture(apiHandler) {
  const elements = new Map();
  const requests = [];
  const responses = [];
  const reloads = [];
  const sessions = [];
  const toasts = [];
  const state = {
    authBlocked: false,
    authRevision: 3,
    sessionId: "session-1",
  };
  const documentRef = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, new FakeElement());
      return elements.get(id);
    },
    querySelector() {
      return null;
    },
    querySelectorAll() {
      return [];
    },
  };
  const runtime = createApprovalRuntime({
    async apiRequest(path, options = {}) {
      requests.push({ options, path });
      return apiHandler({ options, path });
    },
    currentState: state,
    documentRef,
    failureHandler: () => false,
    onAssistantResponse(value) {
      responses.push(value);
    },
    reloadAll: async (options) => {
      reloads.push(options);
    },
    rememberSession(...values) {
      sessions.push(values);
    },
    resetSession() {
      state.sessionId = "";
    },
    toast(value) {
      toasts.push(value);
    },
  });
  return {
    elements,
    reloads,
    requests,
    responses,
    runtime,
    sessions,
    state,
    toasts,
  };
}

test("platform runtime owns pending reads and Action Center rendering", async () => {
  const view = fixture(({ options, path }) => {
    if (path === "/approvals") return [pendingApproval()];
    assert.equal(path, "/secretary/proposals");
    assert.equal(options.omitSession, true);
    return [];
  });

  assert.deepEqual(await view.runtime.loadPendingApprovals(), [pendingApproval()]);
  assert.equal(view.runtime.getPendingCount(), 1);
  assert.deepEqual(view.runtime.getPendingIds(), ["approval-1"]);
  assert.equal(view.elements.get("actionCenter").hidden, false);
  assert.match(view.elements.get("approval-list").innerHTML, /Hành động synthetic/u);
  view.runtime.destroy();
});

test("Secretary proposal uses its own session without replacing chat session", async () => {
  const external = pendingApproval("secretary-action");
  let externalPending = true;
  const view = fixture(({ options, path }) => {
    if (path === "/approvals") return [];
    if (path === "/secretary/proposals" && options.method === undefined) {
      return externalPending
        ? [{ session_id: "remote-knowledge-session-synthetic", pending_approval: external }]
        : [];
    }
    assert.equal(path, "/approvals/secretary-action/approve");
    assert.equal(options.omitSession, true);
    assert.deepEqual(options.headers, {
      "X-Session-ID": "remote-knowledge-session-synthetic",
    });
    externalPending = false;
    return {
      pending_approvals: [],
      response: "Đã lưu kết quả.",
      session_id: "remote-knowledge-session-synthetic",
      session_mode: "local_assistant",
    };
  });

  assert.deepEqual(await view.runtime.loadPendingApprovals(), [external]);
  assert.equal((await view.runtime.resolve("secretary-action", "once")).resolved, true);
  assert.deepEqual(view.sessions, []);
  assert.equal(view.state.sessionId, "session-1");
  assert.equal(view.runtime.getPendingCount(), 0);
  view.runtime.destroy();
});

test("Secretary inbox remains visible without a chat session", async () => {
  const external = pendingApproval("secretary-only-action");
  const view = fixture(({ options, path }) => {
    assert.equal(path, "/secretary/proposals");
    assert.equal(options.omitSession, true);
    return [{
      session_id: "remote-knowledge-session-secretary-only",
      pending_approval: external,
    }];
  });
  view.state.sessionId = "";

  assert.deepEqual(await view.runtime.loadPendingApprovals(), [external]);
  assert.deepEqual(view.requests.map((item) => item.path), ["/secretary/proposals"]);
  assert.equal(view.runtime.getPendingCount(), 1);
  view.runtime.destroy();
});

test("once and always keep the exact approval payload and execution order", async () => {
  for (const [decision, alwaysAllow] of [["once", false], ["always", true]]) {
    const view = fixture(({ path }) => {
      assert.equal(path, "/approvals/approval-1/approve");
      return {
        pending_approvals: [],
        response: "Đã thực hiện.",
        session_id: "session-2",
        session_mode: "local_assistant",
      };
    });
    view.runtime.render([pendingApproval("approval-1", decision === "always")]);
    if (decision === "once") view.runtime.captureSource("inbox");

    assert.deepEqual(await view.runtime.resolve("approval-1", decision), {
      decision,
      message: "Đã thực hiện.",
      resolved: true,
    });
    assert.deepEqual(JSON.parse(view.requests[0].options.body), {
      always_allow: alwaysAllow,
    });
    assert.deepEqual(view.sessions, [["session-2", "local_assistant"]]);
    assert.deepEqual(view.responses, ["Đã thực hiện."]);
    assert.deepEqual(view.reloads, [{
      foreground: true,
      sourcePanel: decision === "once" ? "inbox" : null,
    }]);
    assert.deepEqual(view.toasts, ["Đã thực hiện."]);
    view.runtime.destroy();
  }
});

test("reject uses the existing endpoint without an approval grant body", async () => {
  const view = fixture(({ path }) => {
    assert.equal(path, "/approvals/action%2F7/reject");
    return {
      pending_approvals: [],
      response: "Đã từ chối.",
      session_id: "session-1",
      session_mode: "local_assistant",
    };
  });
  view.runtime.render([pendingApproval("action/7")]);

  assert.equal((await view.runtime.resolve("action/7", "reject")).resolved, true);
  assert.equal(view.requests.length, 1);
  assert.equal(view.requests[0].options.method, "POST");
  assert.equal(view.requests[0].options.body, undefined);
  view.runtime.destroy();
});
