import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const daily = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
);
const storage = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/daily-focus-storage.js",
    import.meta.url,
  ),
);

const values = new Map();
let failGet = false;
let failSet = false;
globalThis.localStorage = {
  getItem(key) {
    if (failGet) throw new Error("storage unavailable");
    return values.get(key) ?? null;
  },
  setItem(key, value) {
    if (failSet) throw new Error("quota");
    values.set(key, value);
  },
};

const TIMEZONE = "Asia/Ho_Chi_Minh";
const NOW = Date.parse("2026-07-28T09:00:00+07:00");
const COMPLETED_AT = NOW + 60_000;

function resetStorage() {
  values.clear();
  failGet = false;
  failSet = false;
}

function planStateForTodo(todoId, mutationId = `plan-storage-${todoId}`) {
  return daily.setDailyFocusPlan(
    daily.createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId,
      todoTitle: `Báo cáo ${todoId}`,
      nextAction: "Viết kết luận",
      targetSessions: 1,
      mutationId,
    },
    NOW,
  ).state;
}

function planState() {
  return planStateForTodo(7, "plan-storage");
}

function creditState() {
  const credited = daily.recordDailyFocusCompletion(
    runState(),
    {
      id: "phase-storage",
      todoId: 7,
      todoTitle: "Báo cáo",
      automationRunId: "run-storage",
      startedAt: NOW,
      completedAt: COMPLETED_AT,
      durationSeconds: 60,
    },
    TIMEZONE,
    COMPLETED_AT,
  ).state;
  return daily.completeDailyFocusRunBreak(
    credited,
    {
      planRunId: "run-storage",
      breakPhaseId: "break-storage",
      completedAt: COMPLETED_AT + 1_000,
    },
    COMPLETED_AT + 1_000,
  ).state;
}

function runState() {
  return daily.allocateDailyFocusRun(
    planState(),
    { timezone: TIMEZONE, id: "run-storage" },
    NOW,
  ).state;
}

test("stale tabs merge an append-only run and its credit without duplicates", () => {
  resetStorage();
  const first = storage.saveDailyFocusState(runState(), COMPLETED_AT);
  assert.equal(first.persisted, true);
  assert.equal(first.state.days[0].runs.length, 1);

  const second = storage.saveDailyFocusState(
    creditState(),
    COMPLETED_AT,
  );
  assert.equal(second.persisted, true);
  assert.equal(second.state.days.length, 1);
  assert.equal(second.state.days[0].runs.length, 1);
  assert.equal(second.state.phaseCredits.length, 1);
  const summary = daily.summarizeDailyFocusDay(
    second.state,
    "2026-07-28",
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 1);

  const duplicate = storage.saveDailyFocusState(
    creditState(),
    COMPLETED_AT,
  );
  assert.equal(duplicate.persisted, true);
  assert.equal(duplicate.state.days.length, 1);
  assert.equal(duplicate.state.days[0].runs.length, 1);
  assert.equal(duplicate.state.phaseCredits.length, 1);

  const loaded = storage.loadDailyFocusState(COMPLETED_AT);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.storageAvailable, true);
  assert.deepEqual(loaded.state, duplicate.state);
});

test("migrates v3 to v4 preserving historical progress and rollback", () => {
  resetStorage();
  const currentShape = daily.recordDailyFocusCompletion(
    runState(),
    {
      id: "auto-v3-storage",
      todoId: 7,
      todoTitle: "Báo cáo",
      automationRunId: "run-storage",
      startedAt: NOW,
      completedAt: COMPLETED_AT,
      durationSeconds: 60,
    },
    TIMEZONE,
    COMPLETED_AT,
  ).state;
  const previous = {
    version: 3,
    days: currentShape.days,
    phaseCredits: currentShape.phaseCredits.map(
      ({ breakCompletedAt: _completed, breakPhaseId: _breakId, ...credit }) =>
        credit,
    ),
  };
  const previousRaw = JSON.stringify(previous);
  values.set(
    daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
    previousRaw,
  );

  const loaded = storage.loadDailyFocusState(COMPLETED_AT);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.state.version, 4);
  assert.equal(loaded.state.days[0].plan.todoId, 7);
  assert.equal(loaded.state.days[0].runs.length, 1);
  assert.equal(loaded.state.days[0].runs[0].targetSessions, 1);
  assert.equal(
    loaded.state.phaseCredits[0].planRunId,
    "run-storage",
  );
  assert.equal(
    loaded.state.phaseCredits[0].breakCompletedAt,
    COMPLETED_AT,
  );
  assert.match(
    loaded.state.phaseCredits[0].breakPhaseId,
    /^v3-break-/u,
  );
  const summary = daily.summarizeDailyFocusDay(
    loaded.state,
    "2026-07-28",
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(summary.sessions, 1);
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 1);

  const saved = storage.saveDailyFocusState(loaded.state, COMPLETED_AT);
  assert.equal(saved.persisted, true);
  assert.equal(
    JSON.parse(values.get(daily.DAILY_FOCUS_STORAGE_KEY)).version,
    4,
  );
  assert.equal(
    values.get(daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY),
    previousRaw,
  );
});

test("loads fallback snapshots in v3, v2, then v1 priority order", () => {
  resetStorage();
  const v3 = {
    ...planStateForTodo(9),
    version: 3,
  };
  const legacyShape = (version, todoId) => {
    const state = planStateForTodo(todoId);
    return {
      version,
      days: state.days.map(({ runs: _runs, ...day }) => day),
      phaseCredits: [],
    };
  };
  const v2 = legacyShape(2, 8);
  const v1 = legacyShape(1, 7);
  values.set(daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY, JSON.stringify(v3));
  values.set(daily.COMPAT_DAILY_FOCUS_STORAGE_KEY, JSON.stringify(v2));
  values.set(daily.LEGACY_DAILY_FOCUS_STORAGE_KEY, JSON.stringify(v1));

  let loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.state.version, 4);
  assert.equal(loaded.state.days[0].plan.todoId, 9);

  values.delete(daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY);
  loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.state.days[0].plan.todoId, 8);

  values.delete(daily.COMPAT_DAILY_FOCUS_STORAGE_KEY);
  loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.state.days[0].plan.todoId, 7);
});

test("the first v4 save merges the latest v3 update from an older tab", () => {
  resetStorage();
  const initial = planStateForTodo(7, "plan-before-v4-load");
  values.set(
    daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
    JSON.stringify({ ...initial, version: 3 }),
  );
  const loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.state.days[0].plan.todoId, 7);

  const newer = daily.setDailyFocusPlan(
    initial,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Báo cáo mới từ tab v3",
      nextAction: "Giữ update vừa ghi trước migration",
      targetSessions: 2,
      mutationId: "plan-latest-v3-tab",
    },
    NOW + 1_000,
  ).state;
  values.set(
    daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY,
    JSON.stringify({ ...newer, version: 3 }),
  );

  const saved = storage.saveDailyFocusState(loaded.state, NOW + 2_000);
  assert.equal(saved.persisted, true);
  assert.equal(saved.state.days[0].plan.todoId, 8);
  assert.equal(saved.state.days[0].plan.mutationId, "plan-latest-v3-tab");
  assert.notEqual(
    values.get(daily.PREVIOUS_DAILY_FOCUS_STORAGE_KEY),
    values.get(daily.DAILY_FOCUS_STORAGE_KEY),
  );
});

test("a stored close is terminal across stale plans and competing closes", () => {
  resetStorage();
  const base = planState();
  const firstClosedAt = NOW + 5_000;
  const firstClose = daily.closeDailyFocusDay(
    base,
    {
      timezone: TIMEZONE,
      id: "close-first",
      reflection: "Tổng kết đầu tiên.",
      nextStep: "",
    },
    firstClosedAt,
  ).state;
  storage.saveDailyFocusState(firstClose, firstClosedAt);

  const staleLatePlan = daily.setDailyFocusPlan(
    base,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Kế hoạch stale",
      nextAction: "Không được hồi sinh",
      targetSessions: 3,
      mutationId: "plan-after-close",
    },
    firstClosedAt + 1_000,
  ).state;
  const afterStaleSave = storage.saveDailyFocusState(
    staleLatePlan,
    firstClosedAt + 1_000,
  );
  let day = daily.findDailyFocusDay(
    afterStaleSave.state,
    "2026-07-28",
    TIMEZONE,
    firstClosedAt + 1_000,
  );
  assert.equal(day.close.id, "close-first");
  assert.equal(day.plan.todoId, 7);
  assert.equal(day.plan.mutationId, "plan-storage");

  const competingClose = daily.closeDailyFocusDay(
    base,
    {
      timezone: TIMEZONE,
      id: "close-second",
      reflection: "Tổng kết đến sau.",
      nextStep: "",
    },
    firstClosedAt + 2_000,
  ).state;
  const afterCompetingSave = storage.saveDailyFocusState(
    competingClose,
    firstClosedAt + 2_000,
  );
  day = daily.findDailyFocusDay(
    afterCompetingSave.state,
    "2026-07-28",
    TIMEZONE,
    firstClosedAt + 2_000,
  );
  assert.equal(day.close.id, "close-first");
  assert.equal(day.close.reflection, "Tổng kết đầu tiên.");
  assert.equal(day.plan.todoId, 7);
});

test("corrupt storage loads an empty fail-safe state", () => {
  resetStorage();
  values.set(daily.DAILY_FOCUS_STORAGE_KEY, "{not-json");

  const loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.reason, "corrupt");
  assert.equal(loaded.storageAvailable, true);
  assert.deepEqual(loaded.state, daily.createDailyFocusState());
});

test("a newer storage version is never overwritten", () => {
  resetStorage();
  const futureValue = JSON.stringify({
    version: daily.DAILY_FOCUS_STATE_VERSION + 1,
    days: [{ private: "future-data" }],
  });
  values.set(daily.DAILY_FOCUS_STORAGE_KEY, futureValue);

  const loaded = storage.loadDailyFocusState(NOW);
  assert.equal(loaded.reason, "unsupported_version");
  assert.deepEqual(loaded.state, daily.createDailyFocusState());

  const saved = storage.saveDailyFocusState(planState(), NOW);
  assert.equal(saved.persisted, false);
  assert.equal(saved.reason, "unsupported_version");
  assert.equal(values.get(daily.DAILY_FOCUS_STORAGE_KEY), futureValue);
});

test("quota and unavailable storage preserve valid in-memory state", () => {
  resetStorage();
  failSet = true;
  const candidate = planState();
  const failedSave = storage.saveDailyFocusState(candidate, NOW);
  assert.equal(failedSave.persisted, false);
  assert.equal(failedSave.reason, "unavailable");
  assert.deepEqual(failedSave.state, candidate);

  failSet = false;
  failGet = true;
  const failedLoad = storage.loadDailyFocusState(NOW);
  assert.equal(failedLoad.storageAvailable, false);
  assert.equal(failedLoad.reason, "unavailable");
  assert.deepEqual(failedLoad.state, daily.createDailyFocusState());
});
