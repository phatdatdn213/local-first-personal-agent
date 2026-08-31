import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const sourcePath = new URL(
  "../../src/interfaces/static/js/focus-session-state.js",
  import.meta.url,
);
const focus = await importModuleGraph(sourcePath);

const {
  FOCUS_SESSION_HISTORY_DAYS,
  FOCUS_SESSION_HISTORY_LIMIT,
  FOCUS_SESSION_STATE_VERSION,
  abandonFocusSession,
  beginFocusSession,
  completeFocusSession,
  createFocusSessionState,
  normalizeFocusSessionState,
  reconcileFocusTodoSelection,
  selectFocusTodo,
  summarizeFocusHistory,
} = focus;

const NOW = Date.UTC(2026, 6, 27, 9, 0, 0);
const FOCUS_SECONDS = 25 * 60;

function selectedState(todoId = 7) {
  return selectFocusTodo(createFocusSessionState(), todoId, NOW);
}

function activeState({
  id = "focus-session-1",
  automationRunId = null,
  todoId = 7,
  title = "Chuẩn bị báo cáo",
  startedAt = NOW,
} = {}) {
  const selected = selectedState(todoId);
  return beginFocusSession(
    selected,
    {
      id,
      automationRunId,
      todo: { id: todoId, title },
      startedAt,
      plannedSeconds: FOCUS_SECONDS,
    },
    NOW,
  );
}

function historyRecord(index, completedAt = NOW - index * 1000) {
  return {
    id: `focus-${index}`,
    todoId: null,
    todoTitle: null,
    startedAt: completedAt - FOCUS_SECONDS * 1000,
    completedAt,
    durationSeconds: FOCUS_SECONDS,
  };
}

test("creates a separate versioned state and rejects corrupt versions", () => {
  const expected = {
    version: FOCUS_SESSION_STATE_VERSION,
    selectedTodoId: null,
    activeSession: null,
    history: [],
  };

  assert.deepEqual(createFocusSessionState(), expected);
  assert.deepEqual(normalizeFocusSessionState(null, NOW), expected);
  assert.deepEqual(normalizeFocusSessionState([], NOW), expected);
  assert.deepEqual(
    normalizeFocusSessionState({ version: 999 }, NOW),
    expected,
  );
});

test("selection accepts positive Todo IDs and is locked by an active focus", () => {
  assert.equal(selectFocusTodo(createFocusSessionState(), -1, NOW), null);
  assert.equal(selectFocusTodo(createFocusSessionState(), "abc", NOW), null);
  assert.equal(selectFocusTodo(createFocusSessionState(), true, NOW), null);
  assert.equal(selectFocusTodo(createFocusSessionState(), [7], NOW), null);
  assert.equal(selectFocusTodo(createFocusSessionState(), "7", NOW).selectedTodoId, 7);

  assert.equal(
    normalizeFocusSessionState(
      {
        version: FOCUS_SESSION_STATE_VERSION,
        selectedTodoId: true,
        activeSession: null,
        history: [],
      },
      NOW,
    ).selectedTodoId,
    null,
  );

  const active = activeState();
  const attemptedChange = selectFocusTodo(active, 8, NOW);
  assert.equal(attemptedChange.selectedTodoId, 7);
  assert.equal(attemptedChange.activeSession.id, "focus-session-1");
});

test("start snapshots only the selected Todo identity and title", () => {
  const active = activeState();

  assert.equal(active.activeSession.todoId, 7);
  assert.equal(active.activeSession.todoTitle, "Chuẩn bị báo cáo");
  assert.equal(active.activeSession.startedAt, NOW);
  assert.equal(active.activeSession.plannedSeconds, FOCUS_SECONDS);
  assert.deepEqual(active.history, []);

  const secondStart = beginFocusSession(
    active,
    {
      id: "replacement",
      todo: { id: 8, title: "Không được thay" },
      startedAt: NOW + 1_000,
      plannedSeconds: FOCUS_SECONDS,
    },
    NOW + 1_000,
  );
  assert.equal(secondStart.activeSession.id, "focus-session-1");
});

test("an unverified or mismatched Todo starts as free focus", () => {
  const selected = selectedState(7);
  const active = beginFocusSession(
    selected,
    {
      id: "free-fallback",
      todo: { id: 8, title: "Todo khác" },
      startedAt: NOW,
      plannedSeconds: FOCUS_SECONDS,
    },
    NOW,
  );

  assert.equal(active.selectedTodoId, 7);
  assert.equal(active.activeSession.todoId, null);
  assert.equal(active.activeSession.todoTitle, null);
});

test("natural completion records exactly once and preserves the Todo snapshot", () => {
  const active = activeState();
  const completedAt = NOW + FOCUS_SECONDS * 1000;
  const first = completeFocusSession(active, completedAt, completedAt);

  assert.equal(first.record.id, "focus-session-1");
  assert.equal(first.record.automationRunId, null);
  assert.equal(first.record.todoId, 7);
  assert.equal(first.record.todoTitle, "Chuẩn bị báo cáo");
  assert.equal(first.state.activeSession, null);
  assert.equal(first.state.history.length, 1);

  const duplicate = completeFocusSession(
    first.state,
    completedAt,
    completedAt,
  );
  assert.equal(duplicate.record, null);
  assert.equal(duplicate.state.history.length, 1);
});

test("automation provenance survives active state, history, and legacy normalization", () => {
  const automatic = activeState({ automationRunId: " daily-run-1 " });
  assert.equal(automatic.activeSession.automationRunId, "daily-run-1");

  const completedAt = NOW + FOCUS_SECONDS * 1000;
  const completed = completeFocusSession(
    automatic,
    completedAt,
    completedAt,
  );
  assert.equal(completed.record.automationRunId, "daily-run-1");
  assert.equal(
    completed.state.history[0].automationRunId,
    "daily-run-1",
  );

  const legacy = normalizeFocusSessionState(
    {
      ...createFocusSessionState(),
      history: [historyRecord(1, NOW)],
    },
    NOW,
  );
  assert.equal(legacy.history[0].automationRunId, null);

  const invalid = activeState({ automationRunId: "x".repeat(129) });
  assert.equal(invalid.activeSession.automationRunId, null);
});

test("abandon clears an unfinished session without creating history", () => {
  const abandoned = abandonFocusSession(activeState(), NOW + 1_000);

  assert.equal(abandoned.activeSession, null);
  assert.deepEqual(abandoned.history, []);
  assert.equal(abandoned.selectedTodoId, 7);
});

test("a removed Todo cannot change the active snapshot", () => {
  const active = activeState();
  const whileActive = reconcileFocusTodoSelection(active, [], NOW);
  assert.equal(whileActive.selectedTodoId, 7);
  assert.equal(whileActive.activeSession.todoTitle, "Chuẩn bị báo cáo");

  const abandoned = abandonFocusSession(whileActive, NOW);
  const reconciled = reconcileFocusTodoSelection(abandoned, [], NOW);
  assert.equal(reconciled.selectedTodoId, null);
});

test("invalid timestamps, durations, and oversized IDs fail closed", () => {
  const selected = selectedState();

  assert.equal(
    beginFocusSession(
      selected,
      {
        id: "future",
        todo: { id: 7, title: "Todo" },
        startedAt: NOW + 6 * 60 * 1000,
        plannedSeconds: FOCUS_SECONDS,
      },
      NOW,
    ),
    null,
  );
  assert.equal(
    beginFocusSession(
      selected,
      {
        id: "too-short",
        todo: { id: 7, title: "Todo" },
        startedAt: NOW,
        plannedSeconds: 59,
      },
      NOW,
    ),
    null,
  );
  assert.equal(
    beginFocusSession(
      selected,
      {
        id: "x".repeat(129),
        todo: { id: 7, title: "Todo" },
        startedAt: NOW,
        plannedSeconds: FOCUS_SECONDS,
      },
      NOW,
    ),
    null,
  );
});

test("cannot credit a full session before its planned duration elapsed", () => {
  const active = activeState();
  const impossible = completeFocusSession(
    active,
    NOW + 1_000,
    NOW + 1_000,
  );

  assert.equal(impossible.record, null);
  assert.equal(impossible.state.activeSession.id, "focus-session-1");

  const normalized = normalizeFocusSessionState(
    {
      version: FOCUS_SESSION_STATE_VERSION,
      selectedTodoId: null,
      activeSession: null,
      history: [
        {
          ...historyRecord(1, NOW + 1_000),
          startedAt: NOW,
        },
      ],
    },
    NOW + 1_000,
  );
  assert.deepEqual(normalized.history, []);
});

test("completed history tombstones a stale active session with the same ID", () => {
  const completedAt = NOW + FOCUS_SECONDS * 1000;
  const normalized = normalizeFocusSessionState(
    {
      ...activeState(),
      history: [
        {
          id: "focus-session-1",
          todoId: 7,
          todoTitle: "Chuẩn bị báo cáo",
          startedAt: NOW,
          completedAt,
          durationSeconds: FOCUS_SECONDS,
        },
      ],
    },
    completedAt,
  );

  assert.equal(normalized.activeSession, null);
  assert.equal(normalized.history.length, 1);
});

test("history keeps the newest unique 2,000 records within 365 days", () => {
  const records = Array.from(
    { length: FOCUS_SESSION_HISTORY_LIMIT + 1 },
    (_, index) => historyRecord(index),
  );
  records.push({
    ...historyRecord(5, NOW + 60_000),
    id: "focus-5",
  });
  records.push(
    historyRecord(
      99_999,
      NOW - (FOCUS_SESSION_HISTORY_DAYS + 1) * 24 * 60 * 60 * 1000,
    ),
  );

  const normalized = normalizeFocusSessionState(
    {
      version: FOCUS_SESSION_STATE_VERSION,
      selectedTodoId: null,
      activeSession: null,
      history: records,
    },
    NOW + 60_000,
  );

  assert.equal(normalized.history.length, FOCUS_SESSION_HISTORY_LIMIT);
  assert.equal(normalized.history[0].id, "focus-5");
  assert.equal(
    normalized.history.filter((record) => record.id === "focus-5").length,
    1,
  );
  assert.ok(
    normalized.history.every(
      (record) =>
        record.completedAt >=
        NOW -
          FOCUS_SESSION_HISTORY_DAYS * 24 * 60 * 60 * 1000,
    ),
  );
});

test("daily summary derives sessions and duration without another store", () => {
  const state = normalizeFocusSessionState(
    {
      version: FOCUS_SESSION_STATE_VERSION,
      selectedTodoId: null,
      activeSession: null,
      history: [
        historyRecord(1, NOW),
        historyRecord(2, NOW + FOCUS_SECONDS * 1000),
        historyRecord(3, NOW - 24 * 60 * 60 * 1000),
      ],
    },
    NOW + FOCUS_SECONDS * 1000,
  );
  const summary = summarizeFocusHistory(
    state,
    NOW - 1,
    NOW + FOCUS_SECONDS * 1000 + 1,
  );

  assert.deepEqual(summary, {
    sessions: 2,
    durationSeconds: 2 * FOCUS_SECONDS,
  });
});
