import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/focus-session-events.js",
    import.meta.url,
  ),
  "utf8",
);
const events = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const {
  FOCUS_SESSION_EVENT_CONTRACT_VERSION,
  publishFocusSessionCompletion,
  publishFocusSessionEnd,
  subscribeFocusSessionCompletions,
  subscribeFocusSessionEnds,
} = events;

const STARTED_AT = Date.parse("2026-07-28T09:00:00+07:00");

function record(overrides = {}) {
  return {
    id: "phase-event-1",
    todoId: 7,
    todoTitle: "Chuẩn bị báo cáo",
    startedAt: STARTED_AT,
    completedAt: STARTED_AT + 60_000,
    durationSeconds: 60,
    privateDescription: "Không được phát ra event",
    ...overrides,
  };
}

test("publishes a frozen minimal completion envelope", () => {
  const received = [];
  const unsubscribe = subscribeFocusSessionCompletions((event) => {
    received.push(event);
  });
  try {
    assert.equal(
      publishFocusSessionCompletion({
        record: record(),
        persisted: true,
      }),
      true,
    );
  } finally {
    unsubscribe();
  }

  assert.equal(received.length, 1);
  assert.equal(
    received[0].contractVersion,
    FOCUS_SESSION_EVENT_CONTRACT_VERSION,
  );
  assert.equal(received[0].type, "focus_session.completed");
  assert.equal(received[0].persisted, true);
  assert.deepEqual(received[0].record, {
    id: "phase-event-1",
    automationRunId: null,
    todoId: 7,
    todoTitle: "Chuẩn bị báo cáo",
    startedAt: STARTED_AT,
    completedAt: STARTED_AT + 60_000,
    durationSeconds: 60,
  });
  assert.equal("privateDescription" in received[0].record, false);
  assert.ok(Object.isFrozen(received[0]));
  assert.ok(Object.isFrozen(received[0].record));
});

test("publishes completed and abandoned terminal records on the bounded end channel", () => {
  const received = [];
  const unsubscribe = subscribeFocusSessionEnds((event) => received.push(event));
  try {
    assert.equal(
      publishFocusSessionCompletion({ record: record(), persisted: true }),
      true,
    );
    assert.equal(
      publishFocusSessionEnd({
        record: record({
          id: "phase-abandoned",
          completedAt: STARTED_AT + 20_000,
          durationSeconds: 20,
        }),
        persisted: true,
        endStatus: "abandoned",
      }),
      true,
    );
  } finally {
    unsubscribe();
  }
  assert.equal(received.length, 2);
  assert.equal(received[0].record.endStatus, "completed");
  assert.equal(received[1].record.endStatus, "abandoned");
  assert.equal(received[1].record.durationSeconds, 20);
  assert.ok(Object.isFrozen(received[1].record));
});

test("preserves a bounded automation run ID and nulls invalid provenance", () => {
  const received = [];
  const unsubscribe = subscribeFocusSessionCompletions((event) => {
    received.push(event.record);
  });
  try {
    assert.equal(
      publishFocusSessionCompletion({
        record: record({ automationRunId: " daily-run-1 " }),
        persisted: true,
      }),
      true,
    );
    assert.equal(
      publishFocusSessionCompletion({
        record: record({
          id: "invalid-run-provenance",
          automationRunId: "x".repeat(129),
        }),
        persisted: true,
      }),
      true,
    );
  } finally {
    unsubscribe();
  }

  assert.equal(received[0].automationRunId, "daily-run-1");
  assert.equal(received[1].automationRunId, null);
});

test("one throwing listener cannot interrupt other listeners", () => {
  const calls = [];
  const unsubscribeFirst = subscribeFocusSessionCompletions(() => {
    calls.push("first");
  });
  const unsubscribeThrowing = subscribeFocusSessionCompletions(() => {
    throw new Error("listener failure");
  });
  const unsubscribeLast = subscribeFocusSessionCompletions(() => {
    calls.push("last");
  });
  try {
    assert.equal(
      publishFocusSessionCompletion({
        record: record({ id: "isolated-event" }),
        persisted: false,
      }),
      true,
    );
  } finally {
    unsubscribeFirst();
    unsubscribeThrowing();
    unsubscribeLast();
  }
  assert.deepEqual(calls, ["first", "last"]);
});

test("unsubscribe is isolated and duplicate publications remain explicit", () => {
  let activeCalls = 0;
  let removedCalls = 0;
  const unsubscribeActive = subscribeFocusSessionCompletions(() => {
    activeCalls += 1;
  });
  const unsubscribeRemoved = subscribeFocusSessionCompletions(() => {
    removedCalls += 1;
  });
  unsubscribeRemoved();
  try {
    const payload = {
      record: record({ id: "duplicate-transport" }),
      persisted: true,
    };
    assert.equal(publishFocusSessionCompletion(payload), true);
    assert.equal(publishFocusSessionCompletion(payload), true);
  } finally {
    unsubscribeActive();
  }

  assert.equal(activeCalls, 2);
  assert.equal(removedCalls, 0);
});

test("invalid records fail closed without notifying listeners", () => {
  let calls = 0;
  const unsubscribe = subscribeFocusSessionCompletions(() => {
    calls += 1;
  });
  try {
    for (const invalid of [
      null,
      record({ id: " " }),
      record({ durationSeconds: 59 }),
      record({ completedAt: STARTED_AT + 1_000 }),
      record({ startedAt: "not-a-timestamp" }),
    ]) {
      assert.equal(
        publishFocusSessionCompletion({
          record: invalid,
          persisted: true,
        }),
        false,
      );
    }
  } finally {
    unsubscribe();
  }
  assert.equal(calls, 0);
  assert.throws(
    () => subscribeFocusSessionCompletions(null),
    TypeError,
  );
});
