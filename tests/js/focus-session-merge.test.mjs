import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const focus = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/focus-session-state.js",
    import.meta.url,
  ),
);
const { mergeFocusSessionStates } = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/focus-session-state-merge.js",
    import.meta.url,
  ),
);

const NOW = Date.UTC(2026, 7, 15, 3, 0, 0);

function activeSession(id, startedAt) {
  return {
    id,
    automationRunId: null,
    todoId: null,
    todoTitle: null,
    startedAt,
    plannedSeconds: 60,
  };
}

function completedRecord(id, completedAt) {
  return {
    id,
    automationRunId: null,
    todoId: null,
    todoTitle: null,
    startedAt: completedAt - 60_000,
    completedAt,
    durationSeconds: 60,
  };
}

test("Focus Session merge preserves the newer active session", () => {
  const incoming = {
    ...focus.createFocusSessionState(),
    activeSession: activeSession("older", NOW - 120_000),
  };
  const stored = {
    ...focus.createFocusSessionState(),
    activeSession: activeSession("newer", NOW - 60_000),
  };

  const merged = mergeFocusSessionStates(incoming, stored, { now: NOW });

  assert.equal(merged.activeSession.id, "newer");
});

test("Focus Session merge treats completed history as a tombstone", () => {
  const incoming = {
    ...focus.createFocusSessionState(),
    history: [completedRecord("closed", NOW)],
  };
  const stored = {
    ...focus.createFocusSessionState(),
    activeSession: activeSession("closed", NOW - 60_000),
  };

  const merged = mergeFocusSessionStates(incoming, stored, { now: NOW });

  assert.equal(merged.activeSession, null);
  assert.deepEqual(merged.history.map((record) => record.id), ["closed"]);
});

test("Focus Session merge retains unique history from both tabs", () => {
  const left = {
    ...focus.createFocusSessionState(),
    history: [completedRecord("left", NOW - 60_000)],
  };
  const right = {
    ...focus.createFocusSessionState(),
    history: [completedRecord("right", NOW)],
  };

  const merged = mergeFocusSessionStates(left, right, { now: NOW });

  assert.deepEqual(
    merged.history.map((record) => record.id),
    ["right", "left"],
  );
});
