import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/voice-approval-bridge.js",
    import.meta.url,
  ),
  "utf8",
);
const bridge = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function fixture(overrides = {}) {
  const calls = [];
  let context = { authRevision: 4, sessionId: "session-1" };
  const approval = bridge.createBoundVoiceApproval({
    actionId: "action-new",
    currentContext: () => context,
    expectedAuthRevision: 4,
    expectedSessionId: "session-1",
    async resolve(actionId, decision) {
      calls.push({ actionId, decision });
      return { message: "Đã xử lý.", resolved: true };
    },
    ...overrides,
  });
  return {
    approval,
    calls,
    setContext(value) {
      context = value;
    },
  };
}

test("forwards only once or reject for the exact captured action", async () => {
  for (const decision of ["once", "reject"]) {
    const view = fixture();
    assert.deepEqual(await view.approval.decide(decision), {
      message: "Đã xử lý.",
      resolved: true,
    });
    assert.deepEqual(view.calls, [{ actionId: "action-new", decision }]);
  }
});

test("never forwards always-allow or compound decisions", async () => {
  const view = fixture();
  for (const decision of ["always", "cho phép rồi xóa", null]) {
    assert.deepEqual(await view.approval.decide(decision), {
      reason: "invalid_voice_decision",
      resolved: false,
    });
  }
  assert.deepEqual(view.calls, []);
});

test("a valid spoken decision is consumed before an ambiguous request", async () => {
  const view = fixture({
    async resolve() {
      throw new Error("connection lost after POST");
    },
  });

  assert.deepEqual(await view.approval.decide("once"), {
    reason: "request_failed",
    resolved: false,
  });
  assert.deepEqual(await view.approval.decide("once"), {
    reason: "already_decided",
    resolved: false,
  });
});

test("session or auth changes invalidate the captured capability", async () => {
  const view = fixture();
  view.setContext({ authRevision: 5, sessionId: "session-1" });
  assert.deepEqual(await view.approval.decide("once"), {
    reason: "context_changed",
    resolved: false,
  });
  assert.deepEqual(view.calls, []);
});

test("invalid construction fails closed", () => {
  assert.equal(bridge.createBoundVoiceApproval({}), null);
  for (const actionId of [" padded ", "bad\u202eid", "x".repeat(129)]) {
    assert.equal(
      bridge.createBoundVoiceApproval({
        actionId,
        currentContext: () => ({}),
        resolve: async () => ({ resolved: true }),
      }),
      null,
    );
  }
});
