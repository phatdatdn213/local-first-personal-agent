import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/pomodoro-state.js",
    import.meta.url,
  ),
  "utf8",
);
const stateUrl = dataModule(stateSource);
const storageSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/pomodoro-storage.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./pomodoro-state.js"', JSON.stringify(stateUrl));

const state = await import(stateUrl);
const storage = await import(dataModule(storageSource));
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

test("loads a fresh v2 state when browser storage is empty", () => {
  globalThis.localStorage = new MemoryStorage();

  const loaded = storage.loadPomodoroState(NOW);

  assert.equal(loaded.version, 2);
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
    [state.LEGACY_POMODORO_STORAGE_KEY],
  );
});

test("does not remove the v1 fallback when the v2 write fails", () => {
  const browserStorage = new MemoryStorage([
    [state.LEGACY_POMODORO_STORAGE_KEY, '{"version":1}'],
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
  assert.deepEqual(browserStorage.removed, []);
});
