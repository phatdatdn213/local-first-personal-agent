import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
  "utf8",
);
const stateUrl = dataModule(stateSource);
const storageSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/daily-focus-storage.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./daily-focus-state.js"', JSON.stringify(stateUrl));
const daily = await import(stateUrl);
const storage = await import(dataModule(storageSource));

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

function planState() {
  return daily.setDailyFocusPlan(
    daily.createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Báo cáo",
      nextAction: "Viết kết luận",
      targetSessions: 1,
      mutationId: "plan-storage",
    },
    NOW,
  ).state;
}

function creditState() {
  return daily.recordDailyFocusCompletion(
    daily.createDailyFocusState(),
    {
      id: "phase-storage",
      todoId: 7,
      todoTitle: "Báo cáo",
      startedAt: NOW,
      completedAt: COMPLETED_AT,
      durationSeconds: 60,
    },
    TIMEZONE,
    COMPLETED_AT,
  ).state;
}

test("stale tabs merge plan and append-only phase credit without duplicates", () => {
  resetStorage();
  const first = storage.saveDailyFocusState(planState(), COMPLETED_AT);
  assert.equal(first.persisted, true);

  const second = storage.saveDailyFocusState(
    creditState(),
    COMPLETED_AT,
  );
  assert.equal(second.persisted, true);
  assert.equal(second.state.days.length, 1);
  assert.equal(second.state.phaseCredits.length, 1);

  const duplicate = storage.saveDailyFocusState(
    creditState(),
    COMPLETED_AT,
  );
  assert.equal(duplicate.persisted, true);
  assert.equal(duplicate.state.days.length, 1);
  assert.equal(duplicate.state.phaseCredits.length, 1);

  const loaded = storage.loadDailyFocusState(COMPLETED_AT);
  assert.equal(loaded.reason, "loaded");
  assert.equal(loaded.storageAvailable, true);
  assert.deepEqual(loaded.state, duplicate.state);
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
