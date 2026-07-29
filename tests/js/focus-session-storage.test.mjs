import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/focus-session-state.js",
    import.meta.url,
  ),
  "utf8",
);
const stateUrl = dataModule(stateSource);
const storageSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/focus-session-storage.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./focus-session-state.js"', JSON.stringify(stateUrl));
const storage = await import(dataModule(storageSource));
const focus = await import(stateUrl);

const values = new Map();
globalThis.localStorage = {
  getItem(key) {
    return values.get(key) ?? null;
  },
  setItem(key, value) {
    values.set(key, value);
  },
};

function completedState(id, completedAt) {
  const durationSeconds = 60;
  return {
    version: focus.FOCUS_SESSION_STATE_VERSION,
    selectedTodoId: null,
    activeSession: null,
    history: [
      {
        id,
        todoId: null,
        todoTitle: null,
        startedAt: completedAt - durationSeconds * 1000,
        completedAt,
        durationSeconds,
      },
    ],
  };
}

test("save merges append-only history before updating selection", () => {
  values.clear();
  const now = Date.now();
  const first = storage.saveFocusSessionState(
    completedState("phase-a", now - 120_000),
  );
  assert.equal(first.persisted, true);

  const selectionOnly = {
    ...focus.createFocusSessionState(),
    selectedTodoId: 7,
  };
  const second = storage.saveFocusSessionState(selectionOnly);

  assert.equal(second.persisted, true);
  assert.equal(second.state.selectedTodoId, 7);
  assert.equal(second.state.history.length, 1);
  assert.equal(second.state.history[0].id, "phase-a");
});

test("same phase ID keeps the first Todo snapshot across tabs", () => {
  values.clear();
  const now = Date.now();
  const selected = focus.selectFocusTodo(
    focus.createFocusSessionState(),
    7,
    now,
  );
  const first = focus.beginFocusSession(
    selected,
    {
      id: "shared-phase",
      todo: { id: 7, title: "Snapshot đầu tiên" },
      startedAt: now,
      plannedSeconds: 60,
    },
    now,
  );
  storage.saveFocusSessionState(first);

  const competing = {
    ...first,
    activeSession: {
      ...first.activeSession,
      todoTitle: "Snapshot đến sau",
    },
  };
  const merged = storage.saveFocusSessionState(competing);

  assert.equal(
    merged.state.activeSession.todoTitle,
    "Snapshot đầu tiên",
  );
});

test("completed history prevents a stale tab from reviving the same phase", () => {
  values.clear();
  const now = Date.now();
  storage.saveFocusSessionState(completedState("phase-done", now));
  const stale = {
    ...focus.createFocusSessionState(),
    activeSession: {
      id: "phase-done",
      todoId: null,
      todoTitle: null,
      startedAt: now - 60_000,
      plannedSeconds: 60,
    },
  };
  const merged = storage.saveFocusSessionState(stale);

  assert.equal(merged.state.activeSession, null);
  assert.equal(merged.state.history.length, 1);
});

test("a delayed close cannot clear a different newer active phase", () => {
  values.clear();
  const now = Date.now();
  const selected = focus.selectFocusTodo(
    focus.createFocusSessionState(),
    7,
    now,
  );
  const newer = focus.beginFocusSession(
    selected,
    {
      id: "phase-new",
      todo: { id: 7, title: "Phiên mới" },
      startedAt: now,
      plannedSeconds: 60,
    },
    now,
  );
  storage.saveFocusSessionState(newer);

  const staleClose = storage.saveFocusSessionState(
    focus.createFocusSessionState(),
    { closedSessionId: "phase-old" },
  );
  assert.equal(staleClose.state.activeSession.id, "phase-new");

  const matchingClose = storage.saveFocusSessionState(
    focus.createFocusSessionState(),
    { closedSessionId: "phase-new" },
  );
  assert.equal(matchingClose.state.activeSession, null);
});

test("corrupt storage loads fail-safe and quota failure keeps memory state", () => {
  values.set(focus.FOCUS_SESSION_STORAGE_KEY, "{not-json");
  assert.deepEqual(
    storage.loadFocusSessionState(),
    focus.createFocusSessionState(),
  );
  const recovered = storage.saveFocusSessionState({
    ...focus.createFocusSessionState(),
    selectedTodoId: 8,
  });
  assert.equal(recovered.persisted, true);
  assert.equal(recovered.state.selectedTodoId, 8);

  values.clear();
  const originalSetItem = globalThis.localStorage.setItem;
  globalThis.localStorage.setItem = () => {
    throw new Error("quota");
  };
  const state = {
    ...focus.createFocusSessionState(),
    selectedTodoId: 9,
  };
  const failed = storage.saveFocusSessionState(state);
  assert.equal(failed.persisted, false);
  assert.equal(failed.state.selectedTodoId, 9);
  globalThis.localStorage.setItem = originalSetItem;
});
