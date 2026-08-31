import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateUrl = await moduleGraphDataUrl(
  new URL(
    "../../src/interfaces/static/js/focus-session-state.js",
    import.meta.url,
  ),
);
const eventsSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/pomodoro-events.js",
    import.meta.url,
  ),
  "utf8",
);
const pomodoroUrl = await moduleGraphDataUrl(
  new URL(
    "../../src/interfaces/static/js/pomodoro-state.js",
    import.meta.url,
  ),
);
const eventsUrl = dataModule(eventsSource);
const lifecycleSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/focus-session-lifecycle.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./focus-session-state.js"', JSON.stringify(stateUrl))
  .replace('"./pomodoro-events.js"', JSON.stringify(eventsUrl))
  .replace('"./pomodoro-state.js"', JSON.stringify(pomodoroUrl));

const focus = await import(stateUrl);
const { POMODORO_EVENTS } = await import(eventsUrl);
const { POMODORO_MODES } = await import(pomodoroUrl);
const { reduceFocusSessionLifecycle } = await import(
  dataModule(lifecycleSource)
);

const NOW = Date.UTC(2026, 6, 27, 9, 0, 0);
const PLANNED_SECONDS = 25 * 60;
const PHASE_ID = "phase-1";

function focusSnapshot({
  running = true,
  phaseId = PHASE_ID,
  phaseStartedAt = NOW,
  automationRunId = null,
} = {}) {
  return {
    mode: POMODORO_MODES.focus,
    running,
    remainingSeconds: PLANNED_SECONDS,
    endsAt: running ? NOW + PLANNED_SECONDS * 1000 : null,
    phaseId,
    phaseStartedAt,
    autoRun:
      automationRunId === null
        ? null
        : { runId: automationRunId, todoId: 7 },
    config: { focusMinutes: 25 },
  };
}

function breakSnapshot() {
  return {
    mode: POMODORO_MODES.shortBreak,
    running: false,
    remainingSeconds: 5 * 60,
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
    config: { focusMinutes: 25 },
  };
}

function selectedState() {
  return focus.selectFocusTodo(focus.createFocusSessionState(), 7, NOW);
}

function startEvent(type = POMODORO_EVENTS.phaseStarted) {
  return {
    type,
    occurredAt: NOW,
    previous: {
      ...focusSnapshot({ running: false, phaseId: null }),
      phaseStartedAt: null,
    },
    current: focusSnapshot(),
    transition: {
      phaseId: PHASE_ID,
      phaseStartedAt: NOW,
      plannedSeconds: PLANNED_SECONDS,
    },
  };
}

function completionEvent() {
  return {
    type: POMODORO_EVENTS.phaseCompleted,
    occurredAt: NOW + PLANNED_SECONDS * 1000,
    previous: {
      ...focusSnapshot(),
      remainingSeconds: 0,
    },
    current: breakSnapshot(),
    transition: {
      phaseId: PHASE_ID,
      phaseStartedAt: NOW,
      plannedSeconds: PLANNED_SECONDS,
      completedMode: POMODORO_MODES.focus,
      nextMode: POMODORO_MODES.shortBreak,
    },
  };
}

test("start, pause, resume, and natural completion keep one phase ID", () => {
  const started = reduceFocusSessionLifecycle(
    selectedState(),
    startEvent(),
    {
      todo: { id: 7, title: "Chuẩn bị báo cáo" },
      now: NOW,
    },
  );
  assert.equal(started.outcome, "active");
  assert.equal(started.state.activeSession.id, PHASE_ID);

  const paused = reduceFocusSessionLifecycle(
    started.state,
    {
      ...startEvent(POMODORO_EVENTS.phasePaused),
      current: focusSnapshot({ running: false }),
    },
    { now: NOW + 10 * 60 * 1000 },
  );
  assert.equal(paused.outcome, "unchanged");
  assert.equal(paused.state.activeSession.id, PHASE_ID);

  const resumed = reduceFocusSessionLifecycle(
    paused.state,
    {
      ...startEvent(),
      occurredAt: NOW + 12 * 60 * 1000,
      current: {
        ...focusSnapshot(),
        endsAt: NOW + 27 * 60 * 1000,
      },
    },
    { now: NOW + 12 * 60 * 1000 },
  );
  assert.equal(resumed.outcome, "unchanged");
  assert.equal(resumed.state.activeSession.startedAt, NOW);

  const completed = reduceFocusSessionLifecycle(
    resumed.state,
    {
      ...completionEvent(),
      occurredAt: NOW + 27 * 60 * 1000,
      previous: {
        ...completionEvent().previous,
        endsAt: NOW + 27 * 60 * 1000,
      },
    },
    { now: NOW + 27 * 60 * 1000 },
  );
  assert.equal(completed.outcome, "completed");
  assert.equal(completed.state.activeSession, null);
  assert.equal(completed.state.history.length, 1);
  assert.equal(completed.state.history[0].id, PHASE_ID);

  const duplicate = reduceFocusSessionLifecycle(
    completed.state,
    {
      ...completionEvent(),
      occurredAt: NOW + 27 * 60 * 1000,
      previous: {
        ...completionEvent().previous,
        endsAt: NOW + 27 * 60 * 1000,
      },
    },
    { now: NOW + 27 * 60 * 1000 },
  );
  assert.equal(duplicate.outcome, "unchanged");
  assert.equal(duplicate.state.history.length, 1);
});

test("automation run provenance follows the phase through completion", () => {
  const automationRunId = "daily-run-lifecycle-1";
  const startedEvent = {
    ...startEvent(),
    current: focusSnapshot({ automationRunId }),
  };
  const started = reduceFocusSessionLifecycle(
    selectedState(),
    startedEvent,
    {
      todo: { id: 7, title: "Todo" },
      now: NOW,
    },
  );
  assert.equal(
    started.state.activeSession.automationRunId,
    automationRunId,
  );

  const completedEvent = {
    ...completionEvent(),
    previous: {
      ...completionEvent().previous,
      autoRun: { runId: automationRunId, todoId: 7 },
    },
  };
  const completed = reduceFocusSessionLifecycle(
    started.state,
    completedEvent,
    { now: NOW + PLANNED_SECONDS * 1000 },
  );
  assert.equal(completed.record.automationRunId, automationRunId);
  assert.equal(
    completed.state.history[0].automationRunId,
    automationRunId,
  );
});

test("a recovered phase can enrich missing automation provenance", () => {
  const manualStart = reduceFocusSessionLifecycle(
    selectedState(),
    startEvent(),
    {
      todo: { id: 7, title: "Todo" },
      now: NOW,
    },
  );
  assert.equal(manualStart.state.activeSession.automationRunId, null);

  const enriched = reduceFocusSessionLifecycle(
    manualStart.state,
    {
      ...startEvent(POMODORO_EVENTS.storageSynced),
      current: focusSnapshot({ automationRunId: "recovered-run" }),
    },
    { now: NOW + 1_000 },
  );
  assert.equal(enriched.outcome, "active");
  assert.equal(
    enriched.state.activeSession.automationRunId,
    "recovered-run",
  );
});

test("reload and storage sync reconcile stale active state", () => {
  const active = reduceFocusSessionLifecycle(
    selectedState(),
    startEvent(),
    {
      todo: { id: 7, title: "Todo" },
      now: NOW,
    },
  ).state;

  const staleBreak = reduceFocusSessionLifecycle(
    active,
    {
      type: POMODORO_EVENTS.initialized,
      occurredAt: NOW + 1_000,
      previous: null,
      current: breakSnapshot(),
    },
    { now: NOW + 1_000 },
  );
  assert.equal(staleBreak.outcome, "abandoned");
  assert.equal(staleBreak.state.activeSession, null);
  assert.deepEqual(staleBreak.state.history, []);

  const recovered = reduceFocusSessionLifecycle(
    selectedState(),
    {
      type: POMODORO_EVENTS.storageSynced,
      occurredAt: NOW + 1_000,
      previous: breakSnapshot(),
      current: focusSnapshot(),
    },
    {
      todo: { id: 7, title: "Todo" },
      now: NOW + 1_000,
    },
  );
  assert.equal(recovered.outcome, "active");
  assert.equal(recovered.state.activeSession.id, PHASE_ID);
});

test("reset, skip, config, and cycle reset abandon without history", () => {
  for (const type of [
    POMODORO_EVENTS.phaseReset,
    POMODORO_EVENTS.phaseSkipped,
    POMODORO_EVENTS.configApplied,
    POMODORO_EVENTS.cycleReset,
  ]) {
    const active = reduceFocusSessionLifecycle(
      selectedState(),
      startEvent(),
      {
        todo: { id: 7, title: "Todo" },
        now: NOW,
      },
    ).state;
    const abandoned = reduceFocusSessionLifecycle(
      active,
      {
        type,
        occurredAt: NOW + 1_000,
        previous: focusSnapshot(),
        current: breakSnapshot(),
      },
      { now: NOW + 1_000 },
    );
    assert.equal(abandoned.outcome, "abandoned", type);
    assert.equal(abandoned.state.activeSession, null, type);
    assert.deepEqual(abandoned.state.history, [], type);
  }
});

test("unverified Todo selection remains free focus", () => {
  const started = reduceFocusSessionLifecycle(
    selectedState(),
    startEvent(),
    { todo: null, now: NOW },
  );

  assert.equal(started.state.selectedTodoId, 7);
  assert.equal(started.state.activeSession.todoId, null);
  assert.equal(started.state.activeSession.todoTitle, null);
});

test("authoritative early completion abandons an unrecoverable legacy session", () => {
  const started = reduceFocusSessionLifecycle(
    selectedState(),
    startEvent(),
    {
      todo: { id: 7, title: "Todo" },
      now: NOW,
    },
  );
  const earlyCompletion = {
    ...completionEvent(),
    occurredAt: NOW + 5 * 60 * 1000,
    previous: {
      ...completionEvent().previous,
      endsAt: NOW + 5 * 60 * 1000,
    },
  };
  const reconciled = reduceFocusSessionLifecycle(
    started.state,
    earlyCompletion,
    { now: NOW + 5 * 60 * 1000 },
  );

  assert.equal(reconciled.outcome, "abandoned");
  assert.equal(reconciled.state.activeSession, null);
  assert.deepEqual(reconciled.state.history, []);
});

test("legacy paused partial phase resumes with enough inferred elapsed time", () => {
  const inferredStart = NOW - 15 * 60 * 1000;
  const resumeEvent = {
    ...startEvent(),
    current: {
      ...focusSnapshot({ phaseStartedAt: inferredStart }),
      remainingSeconds: 10 * 60,
      endsAt: NOW + 10 * 60 * 1000,
    },
    transition: {
      phaseId: PHASE_ID,
      phaseStartedAt: inferredStart,
      plannedSeconds: PLANNED_SECONDS,
    },
  };
  const started = reduceFocusSessionLifecycle(
    selectedState(),
    resumeEvent,
    {
      todo: { id: 7, title: "Todo" },
      now: NOW,
    },
  );
  const completed = reduceFocusSessionLifecycle(
    started.state,
    {
      ...completionEvent(),
      occurredAt: NOW + 10 * 60 * 1000,
      previous: {
        ...completionEvent().previous,
        phaseStartedAt: inferredStart,
        endsAt: NOW + 10 * 60 * 1000,
      },
    },
    { now: NOW + 10 * 60 * 1000 },
  );

  assert.equal(completed.outcome, "completed");
  assert.equal(completed.state.activeSession, null);
  assert.equal(completed.state.history.length, 1);
});
