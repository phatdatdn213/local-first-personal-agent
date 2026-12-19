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
    this.children = [];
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

  append(...children) {
    this.children.push(...children);
  }

  replaceChildren(...children) {
    this.children = children;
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

function fixture(
  apiHandler,
  refresh = async () => {},
  requestAllowed = (path) => !["/workspace-todo-proposals", "/workspace-food-progress"].includes(path),
) {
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
    createElement() {
      return new FakeElement();
    },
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
    requestAllowed,
    documentRef,
    failureHandler: () => false,
    onAssistantResponse(value) {
      responses.push(value);
    },
    reloadAll: async (options) => {
      reloads.push(options);
      await refresh();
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

test("the active session still loads when separate approval inboxes are excluded", async () => {
  const pending = pendingApproval("local-action");
  const view = fixture(({ path }) => {
    assert.equal(path, "/approvals");
    return [pending];
  }, undefined, (path) => path === "/approvals");
  assert.deepEqual(await view.runtime.loadPendingApprovals(), [pending]);
  assert.deepEqual(view.requests.map(({ path }) => path), ["/approvals"]);
});

test("Workspace Todo approval uses its own session and keeps the active chat", async () => {
  const pending = pendingApproval("workspace-reminder-todo-fixture");
  const proposalSession = "workspace-reminder-todo-fixture";
  let decided = false;
  const view = fixture(({ path, options }) => {
    if (path === "/workspace-todo-proposals") {
      assert.equal(options.omitSession, true);
      return decided ? [] : [{ session_id: proposalSession, pending_approval: pending }];
    }
    if (path === "/approvals") return [];
    assert.equal(path, `/approvals/${pending.id}/approve`);
    assert.equal(options.headers["X-Session-ID"], proposalSession);
    decided = true;
    return { response: "Đã lưu", pending_approvals: [] };
  }, undefined, (path) => path === "/workspace-todo-proposals");
  assert.deepEqual(await view.runtime.loadPendingApprovals(), [pending]);
  await view.runtime.resolve(pending.id, "once");
  assert.equal(decided, true);
  assert.deepEqual(view.sessions, []);
});

test("Food progress stays visible without approvals and renders vault text as text", async () => {
  const view = fixture(({ path, options }) => {
    if (path === "/approvals") return [];
    assert.equal(path, "/workspace-food-progress");
    assert.equal(options.omitSession, true);
    return [{
      booking: "BK-2099-001",
      title: "Brand thử · Quay, dựng, lồng tiếng",
      status: "Đang chờ",
      step: "cho-duyet-demo-01",
      due: "2099-01-01",
      todo_id: 42,
      posting_label: "Chưa xác minh",
      payment_label: "Đã nhận đủ",
      detail: "<img src=x>",
      url: "obsidian://open?vault=fixture",
    }];
  }, undefined, (path) => path === "/workspace-food-progress");

  assert.deepEqual(await view.runtime.loadPendingApprovals(), []);
  assert.equal(view.elements.get("foodProgress").hidden, false);
  const [card] = view.elements.get("foodProgressList").children;
  assert.match(card.children[1].textContent, /Đang chờ · cho-duyet-demo-01 · Hạn 2099-01-01 · Todo #42/);
  assert.equal(card.children[2].textContent, "Đăng bài · Chưa xác minh");
  assert.equal(card.children[3].textContent, "Thanh toán · Đã nhận đủ");
  assert.equal(card.children[4].textContent, "<img src=x>");
  assert.equal(card.children[4].innerHTML, "");
  assert.equal(card.children[5].href, "obsidian://open?vault=fixture");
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

test("terminal response updates originating form and uncertain submission never repeats", async () => {
  const f = fixture(async () => ({ response: "Đã xóa sự kiện", pending_approvals: [], session_id: "session-1" }));
  const status = { textContent: "Lịch chưa thay đổi" };
  f.runtime.trackStatus("delete-1", status);
  await f.runtime.resolve("delete-1", "once");
  assert.equal(status.textContent, "Đã xóa sự kiện");
  await f.runtime.resolve("delete-1", "once");
  assert.equal(f.requests.filter(r => r.options.method === "POST").length, 1);
  const failure = fixture(async () => { throw new Error("timeout"); });
  failure.runtime.trackStatus("uncertain", status);
  await failure.runtime.resolve("uncertain", "once");
  assert.match(status.textContent, /Cần kiểm tra/);
  await failure.runtime.resolve("uncertain", "once");
  assert.equal(failure.requests.length, 1);
});


test("form terminal message waits for canonical list refresh", async () => {
  let finishRefresh;
  const refreshed = new Promise(resolve => { finishRefresh = resolve; });
  const f = fixture(async () => ({ response: "Đã xóa", pending_approvals: [], session_id: "session-1" }), () => refreshed);
  const status = { textContent: "Chờ duyệt" };
  f.runtime.trackStatus("delete-refresh", status);
  const resolving = f.runtime.resolve("delete-refresh", "once");
  await Promise.resolve(); await Promise.resolve();
  assert.equal(status.textContent, "Chờ duyệt");
  finishRefresh(); await resolving;
  assert.equal(status.textContent, "Đã xóa");
});
