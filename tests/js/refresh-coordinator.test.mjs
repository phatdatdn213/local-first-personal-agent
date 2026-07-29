import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/refresh-coordinator.js",
    import.meta.url,
  ),
  "utf8",
);
const coordinatorModule = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);
const { REFRESH_MODES, createRefreshCoordinator } = coordinatorModule;

function deferred() {
  let resolve;
  const promise = new Promise((next) => {
    resolve = next;
  });
  return { promise, resolve };
}

test("runs named tasks independently with allSettled semantics", async () => {
  const coordinator = createRefreshCoordinator();
  const gate = deferred();
  const started = [];

  const pending = coordinator.refresh({
    todos: async () => {
      started.push("todos");
      await gate.promise;
      return ["one"];
    },
    notes: () => {
      started.push("notes");
      throw new Error("notes unavailable");
    },
  });

  await Promise.resolve();
  assert.deepEqual(started.sort(), ["notes", "todos"]);
  assert.equal(coordinator.getState().refreshing, true);

  gate.resolve();
  const outcome = await pending;

  assert.equal(outcome.started, true);
  assert.equal(outcome.stale, false);
  assert.deepEqual(outcome.results.todos, {
    status: "fulfilled",
    value: ["one"],
  });
  assert.equal(outcome.results.notes.status, "rejected");
  assert.equal(outcome.results.notes.reason.message, "notes unavailable");
  assert.equal(coordinator.isCurrent(outcome.revision), true);
  assert.equal(coordinator.getState().refreshing, false);
});

test("skips a background tick while a refresh is active", async () => {
  const coordinator = createRefreshCoordinator();
  const gate = deferred();
  let skippedTaskCalls = 0;

  const active = coordinator.refresh(
    {
      slow: async () => {
        await gate.promise;
        return "done";
      },
    },
    { mode: REFRESH_MODES.background },
  );
  await Promise.resolve();

  const skipped = await coordinator.refresh(
    {
      shouldNotRun: () => {
        skippedTaskCalls += 1;
      },
    },
    { mode: REFRESH_MODES.background },
  );

  assert.equal(skipped.started, false);
  assert.equal(skipped.reason, "in_flight");
  assert.equal(skipped.mode, "background");
  assert.equal(skippedTaskCalls, 0);

  gate.resolve();
  const completed = await active;
  assert.equal(completed.stale, false);
});

test("queues foreground work without overlapping the active batch", async () => {
  const coordinator = createRefreshCoordinator();
  const gate = deferred();
  const events = [];

  const background = coordinator.refresh(
    {
      current: async () => {
        events.push("current:start");
        await gate.promise;
        events.push("current:end");
        return "old";
      },
    },
    { mode: REFRESH_MODES.background },
  );
  await Promise.resolve();

  const foreground = coordinator.refresh(
    {
      requested: () => {
        events.push("requested:start");
        return "new";
      },
    },
    { mode: REFRESH_MODES.foreground },
  );

  assert.deepEqual(events, ["current:start"]);
  gate.resolve();
  const oldOutcome = await background;
  const newOutcome = await foreground;

  assert.deepEqual(events, [
    "current:start",
    "current:end",
    "requested:start",
  ]);
  assert.equal(oldOutcome.stale, true);
  assert.equal(newOutcome.stale, false);
  assert.equal(newOutcome.results.requested.value, "new");
  assert.equal(coordinator.isCurrent(oldOutcome.revision), false);
  assert.equal(coordinator.isCurrent(newOutcome.revision), true);
});

test("retains only the newest queued foreground request", async () => {
  const coordinator = createRefreshCoordinator();
  const gate = deferred();
  const calls = [];

  const active = coordinator.refresh({
    active: async () => {
      await gate.promise;
    },
  });
  await Promise.resolve();

  const older = coordinator.refresh({
    older: () => {
      calls.push("older");
    },
  });
  const newer = coordinator.refresh({
    newer: () => {
      calls.push("newer");
      return 2;
    },
  });

  const olderOutcome = await older;
  assert.equal(olderOutcome.started, false);
  assert.equal(olderOutcome.reason, "superseded");

  gate.resolve();
  const activeOutcome = await active;
  const newerOutcome = await newer;

  assert.equal(activeOutcome.stale, true);
  assert.deepEqual(calls, ["newer"]);
  assert.equal(newerOutcome.stale, false);
});

test("invalidate marks active results stale and cancels queued work", async () => {
  const coordinator = createRefreshCoordinator();
  const gate = deferred();
  let queuedCalls = 0;

  const active = coordinator.refresh({
    active: async () => {
      await gate.promise;
      return "late";
    },
  });
  await Promise.resolve();
  const queued = coordinator.refresh({
    queued: () => {
      queuedCalls += 1;
    },
  });

  const invalidatedRevision = coordinator.invalidate();
  const queuedOutcome = await queued;
  assert.equal(queuedOutcome.started, false);
  assert.equal(queuedOutcome.reason, "invalidated");

  gate.resolve();
  const activeOutcome = await active;
  assert.equal(activeOutcome.stale, true);
  assert.equal(queuedCalls, 0);
  assert.equal(coordinator.isCurrent(activeOutcome.revision), false);
  assert.equal(coordinator.getState().revision, invalidatedRevision);
});

test("rejects invalid modes and non-function tasks", () => {
  const coordinator = createRefreshCoordinator();

  assert.throws(
    () => coordinator.refresh({}, { mode: "urgent" }),
    /Chế độ refresh không hợp lệ/,
  );
  assert.throws(
    () => coordinator.refresh({ todos: true }),
    /todos.*function/,
  );
});
