import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const state = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/pomodoro-state.js",
    import.meta.url,
  ),
);
const storage = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/pomodoro-storage.js",
    import.meta.url,
  ),
);
const NOW = new Date(2026, 6, 29, 9, 0, 0).getTime();

class MemoryStorage {
  constructor(entries = []) {
    this.values = new Map(entries);
    this.removed = [];
    this.failWrites = false;
  }

  getItem(key) {
    return this.values.get(key) ?? null;
  }

  setItem(key, value) {
    if (this.failWrites) throw new Error("quota");
    this.values.set(key, String(value));
  }

  removeItem(key) {
    this.removed.push(key);
    this.values.delete(key);
  }
}

test("loads a fresh v4 state when browser storage is empty", () => {
  globalThis.localStorage = new MemoryStorage();

  const loaded = storage.loadPomodoroState(NOW);

  assert.equal(loaded.version, 4);
  assert.equal(loaded.cycleDate, state.pomodoroLocalDateKey(NOW));
  assert.equal(loaded.completedFocusSessions, 0);
});

test("migrates v1 once, preserving config but not stale cycle progress", () => {
  const legacy = {
    version: 1,
    mode: state.POMODORO_MODES.longBreak,
    running: false,
    completedFocusSessions: 3,
    config: {
      focusMinutes: 40,
      shortBreakMinutes: 8,
      longBreakMinutes: 20,
      longBreakEvery: 3,
    },
  };
  const browserStorage = new MemoryStorage([
    [
      state.LEGACY_POMODORO_STORAGE_KEY,
      JSON.stringify(legacy),
    ],
  ]);
  globalThis.localStorage = browserStorage;

  const loaded = storage.loadPomodoroState(NOW);
  const saved = storage.savePomodoroState(loaded);

  assert.equal(loaded.completedFocusSessions, 0);
  assert.equal(loaded.config.focusMinutes, 40);
  assert.equal(loaded.config.longBreakEvery, 3);
  assert.equal(saved, true);
  assert.ok(browserStorage.values.has(state.POMODORO_STORAGE_KEY));
  assert.equal(
    browserStorage.values.has(state.LEGACY_POMODORO_STORAGE_KEY),
    false,
  );
  assert.deepEqual(
    browserStorage.removed,
    [
      state.COMPAT_POMODORO_STORAGE_KEY,
      state.LEGACY_POMODORO_STORAGE_KEY,
    ],
  );
});

test("migrates v2 progress to v4 and removes obsolete fallback keys", () => {
  const previous = {
    ...state.createPomodoroState(undefined, NOW),
    version: 2,
    completedFocusSessions: 2,
    remainingSeconds: 12 * 60,
  };
  const browserStorage = new MemoryStorage([
    [state.COMPAT_POMODORO_STORAGE_KEY, JSON.stringify(previous)],
    [state.LEGACY_POMODORO_STORAGE_KEY, '{"version":1}'],
  ]);
  globalThis.localStorage = browserStorage;

  const loaded = storage.loadPomodoroState(NOW);
  const saved = storage.savePomodoroState(loaded);

  assert.equal(loaded.version, 4);
  assert.equal(loaded.completedFocusSessions, 2);
  assert.equal(loaded.remainingSeconds, 12 * 60);
  assert.equal(loaded.autoRun, null);
  assert.equal(saved, true);
  assert.equal(
    browserStorage.values.has(state.COMPAT_POMODORO_STORAGE_KEY),
    false,
  );
  assert.equal(
    browserStorage.values.has(state.LEGACY_POMODORO_STORAGE_KEY),
    false,
  );
  assert.deepEqual(browserStorage.removed, [
    state.COMPAT_POMODORO_STORAGE_KEY,
    state.LEGACY_POMODORO_STORAGE_KEY,
  ]);
});

test("migrates a v3 active break and retains the v3 rollback snapshot", () => {
  const previous = {
    ...state.createPomodoroState(undefined, NOW),
    version: 3,
    mode: state.POMODORO_MODES.shortBreak,
    completedFocusSessions: 1,
    autoRun: {
      runId: "v3-active-break",
      todoId: 7,
      cycleDate: state.pomodoroLocalDateKey(NOW),
      stopAfterFocusCount: 3,
      suspended: false,
    },
  };
  const browserStorage = new MemoryStorage([
    [state.PREVIOUS_POMODORO_STORAGE_KEY, JSON.stringify(previous)],
  ]);
  globalThis.localStorage = browserStorage;

  const loaded = storage.loadPomodoroState(NOW);
  const saved = storage.savePomodoroState(loaded);

  assert.equal(loaded.version, 4);
  assert.equal(loaded.autoRun.awaitingBreak, true);
  assert.equal(saved, true);
  assert.ok(browserStorage.values.has(state.POMODORO_STORAGE_KEY));
  assert.ok(browserStorage.values.has(state.PREVIOUS_POMODORO_STORAGE_KEY));
});

test("round-trips a valid active auto-run in v4", () => {
  globalThis.localStorage = new MemoryStorage();
  const armed = state.armPomodoroAutoRun(
    state.createPomodoroState(undefined, NOW),
    { runId: "plan-persisted", todoId: 7, focusSessions: 4 },
    NOW,
  );

  assert.equal(storage.savePomodoroState(armed), true);
  const loaded = storage.loadPomodoroState(NOW);

  assert.deepEqual(loaded.autoRun, armed.autoRun);
  assert.equal(state.isPomodoroAutoRunActive(loaded, NOW), true);
  assert.equal(
    state.pomodoroAutoRunRemainingFocusSessions(loaded, NOW),
    4,
  );
});

test("does not remove fallback keys when the v4 write fails", () => {
  const browserStorage = new MemoryStorage([
    [state.LEGACY_POMODORO_STORAGE_KEY, '{"version":1}'],
    [state.PREVIOUS_POMODORO_STORAGE_KEY, '{"version":3}'],
    [state.COMPAT_POMODORO_STORAGE_KEY, '{"version":2}'],
  ]);
  browserStorage.failWrites = true;
  globalThis.localStorage = browserStorage;

  const saved = storage.savePomodoroState(
    state.createPomodoroState(undefined, NOW),
  );

  assert.equal(saved, false);
  assert.ok(
    browserStorage.values.has(state.LEGACY_POMODORO_STORAGE_KEY),
  );
  assert.ok(
    browserStorage.values.has(state.PREVIOUS_POMODORO_STORAGE_KEY),
  );
  assert.ok(
    browserStorage.values.has(state.COMPAT_POMODORO_STORAGE_KEY),
  );
  assert.deepEqual(browserStorage.removed, []);
});
