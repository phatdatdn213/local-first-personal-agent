import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const sourcePath = new URL(
  "../../src/interfaces/static/js/pomodoro-events.js",
  import.meta.url,
);
const source = await readFile(sourcePath, "utf8");
const events = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const {
  POMODORO_EVENTS,
  POMODORO_EVENT_CONTRACT_VERSION,
  publishPomodoroEvent,
  subscribePomodoroEvents,
} = events;

test("publishes a versioned event and supports unsubscribe", () => {
  const received = [];
  const unsubscribe = subscribePomodoroEvents((event) => {
    received.push(event);
  });
  const published = publishPomodoroEvent({
    type: POMODORO_EVENTS.phaseStarted,
    cause: "user",
    occurredAt: 1_800_000_000_000,
    persisted: true,
    current: { mode: "focus", running: true },
  });

  assert.equal(published, true);
  assert.equal(received.length, 1);
  assert.equal(
    received[0].contractVersion,
    POMODORO_EVENT_CONTRACT_VERSION,
  );
  assert.equal(received[0].type, "phase_started");
  assert.equal(received[0].persisted, true);
  assert.ok(Object.isFrozen(received[0]));

  unsubscribe();
  publishPomodoroEvent({
    type: POMODORO_EVENTS.phasePaused,
    cause: "user",
    occurredAt: 1_800_000_001_000,
  });
  assert.equal(received.length, 1);
});

test("rejects malformed events and isolates optional listeners", () => {
  let safeListenerCalls = 0;
  const unsubscribeBroken = subscribePomodoroEvents(() => {
    throw new Error("consumer failure");
  });
  const unsubscribeSafe = subscribePomodoroEvents(() => {
    safeListenerCalls += 1;
  });

  assert.equal(publishPomodoroEvent({ type: "unknown" }), false);
  assert.equal(
    publishPomodoroEvent({
      type: POMODORO_EVENTS.phaseCompleted,
      cause: "timer",
      occurredAt: 1_800_000_000_000,
    }),
    true,
  );
  assert.equal(safeListenerCalls, 1);

  unsubscribeBroken();
  unsubscribeSafe();
});

test("preserves the explicit local-day boundary cause", () => {
  const received = [];
  const unsubscribe = subscribePomodoroEvents((event) => {
    received.push(event);
  });

  const published = publishPomodoroEvent({
    type: POMODORO_EVENTS.cycleReset,
    cause: "day_boundary",
    occurredAt: 1_800_000_000_000,
    current: {
      mode: "focus",
      completedFocusSessions: 0,
      cycleDate: "2027-01-15",
    },
  });

  assert.equal(published, true);
  assert.equal(received[0].cause, "day_boundary");
  unsubscribe();
});

test("preserves the automation cause for an automatic phase start", () => {
  const received = [];
  const unsubscribe = subscribePomodoroEvents((event) => {
    received.push(event);
  });

  assert.equal(
    publishPomodoroEvent({
      type: POMODORO_EVENTS.phaseStarted,
      cause: "automation",
      occurredAt: 1_800_000_000_000,
    }),
    true,
  );
  assert.equal(received[0].cause, "automation");
  unsubscribe();
});
