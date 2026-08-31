import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/pomodoro-alert-state.js",
    import.meta.url,
  ),
  "utf8",
);
const alerts = await import(dataModule(source));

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

const NOW = Date.parse("2026-07-28T09:00:00+07:00");

function resetStorage() {
  values.clear();
  failGet = false;
  failSet = false;
}

test("new settings enable sound at the requested default volume", () => {
  resetStorage();
  assert.deepEqual(alerts.createPomodoroAlertSettings(), {
    version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
    soundEnabled: true,
    volume: 0.6,
  });
  assert.deepEqual(
    alerts.loadPomodoroAlertSettings(),
    alerts.createPomodoroAlertSettings(),
  );
});

test("settings normalization is strict and clamps numeric volume", () => {
  assert.deepEqual(
    alerts.normalizePomodoroAlertSettings({
      version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
      soundEnabled: false,
      volume: 4,
      ignored: "not persisted",
    }),
    {
      version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
      soundEnabled: false,
      volume: 1,
    },
  );
  assert.deepEqual(
    alerts.normalizePomodoroAlertSettings({
      version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
      soundEnabled: true,
      volume: -0.5,
    }),
    {
      version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
      soundEnabled: true,
      volume: 0,
    },
  );

  for (const malformed of [
    null,
    [],
    { version: 2, soundEnabled: true, volume: 0.8 },
    { version: 1, soundEnabled: "true", volume: 0.8 },
    { version: 1, soundEnabled: true, volume: "0.8" },
    { version: 1, soundEnabled: true, volume: Number.NaN },
  ]) {
    assert.deepEqual(
      alerts.normalizePomodoroAlertSettings(malformed),
      {
        version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
        soundEnabled: false,
        volume: 0.6,
      },
    );
  }
});

test("settings storage is safe on corruption, quota failure, and future data", () => {
  resetStorage();
  values.set(alerts.POMODORO_ALERT_SETTINGS_STORAGE_KEY, "{not-json");
  assert.equal(alerts.loadPomodoroAlertSettings().soundEnabled, false);

  values.clear();
  failSet = true;
  const unavailable = alerts.savePomodoroAlertSettings({
    version: alerts.POMODORO_ALERT_SETTINGS_VERSION,
    soundEnabled: true,
    volume: 0.75,
  });
  assert.equal(unavailable.persisted, false);
  assert.equal(unavailable.settings.volume, 0.75);

  failSet = false;
  const futureValue = JSON.stringify({
    version: alerts.POMODORO_ALERT_SETTINGS_VERSION + 1,
    private: "future-data",
  });
  values.set(alerts.POMODORO_ALERT_SETTINGS_STORAGE_KEY, futureValue);
  const futureSave = alerts.savePomodoroAlertSettings(
    alerts.createPomodoroAlertSettings(),
  );
  assert.equal(futureSave.persisted, false);
  assert.equal(
    values.get(alerts.POMODORO_ALERT_SETTINGS_STORAGE_KEY),
    futureValue,
  );
});

test("dedupe normalization removes invalid entries and keeps 32 latest IDs", () => {
  const phases = Array.from({ length: 35 }, (_, index) => ({
    phaseId: `phase-${index}`,
    alertedAt: NOW + index,
  }));
  phases.push(
    { phaseId: "phase-34", alertedAt: NOW + 100 },
    { phaseId: "", alertedAt: NOW },
    { phaseId: "future", alertedAt: NOW + 6 * 60 * 1000 },
  );

  const normalized = alerts.normalizePomodoroAlertDedupeState(
    {
      version: alerts.POMODORO_ALERT_DEDUPE_VERSION,
      phases,
    },
    NOW,
  );
  assert.equal(normalized.phases.length, 32);
  assert.equal(normalized.phases.at(-1).phaseId, "phase-34");
  assert.equal(normalized.phases.at(-1).alertedAt, NOW + 100);
  assert.equal(
    new Set(normalized.phases.map((phase) => phase.phaseId)).size,
    32,
  );
  assert.equal(
    normalized.phases.some((phase) => phase.phaseId === "future"),
    false,
  );
});

test("claiming a phase is best-effort and suppresses later duplicate claims", () => {
  resetStorage();
  const first = alerts.claimPomodoroPhaseAlert(" phase-a ", NOW);
  assert.deepEqual(first, {
    claimed: true,
    persisted: true,
    reason: "claimed",
  });
  assert.equal(alerts.hasPomodoroPhaseAlerted("phase-a", NOW), true);
  assert.deepEqual(alerts.claimPomodoroPhaseAlert("phase-a", NOW + 1), {
    claimed: false,
    persisted: true,
    reason: "duplicate",
  });
  assert.deepEqual(alerts.claimPomodoroPhaseAlert("", NOW), {
    claimed: false,
    persisted: false,
    reason: "invalid_phase_id",
  });
});

test("a storage failure returns a non-persisted best-effort claim", () => {
  resetStorage();
  failGet = true;
  const claim = alerts.claimPomodoroPhaseAlert("phase-offline", NOW);
  assert.deepEqual(claim, {
    claimed: true,
    persisted: false,
    reason: "storage_unavailable",
  });
});

test("future dedupe state is not overwritten", () => {
  resetStorage();
  const futureValue = JSON.stringify({
    version: alerts.POMODORO_ALERT_DEDUPE_VERSION + 1,
    phases: [{ phaseId: "future-phase", alertedAt: NOW }],
  });
  values.set(alerts.POMODORO_ALERT_DEDUPE_STORAGE_KEY, futureValue);
  const claim = alerts.claimPomodoroPhaseAlert("phase-current", NOW);
  assert.deepEqual(claim, {
    claimed: true,
    persisted: false,
    reason: "storage_unavailable",
  });
  assert.equal(
    values.get(alerts.POMODORO_ALERT_DEDUPE_STORAGE_KEY),
    futureValue,
  );
});
