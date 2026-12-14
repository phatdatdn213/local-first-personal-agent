import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

async function createFixture() {
  const dailyUrl = dataModule(`
    let initializeCount = 0;
    let destroyCount = 0;
    let refreshes = [];
    let options = null;
    export function initializeDailyFocus(nextOptions) {
      initializeCount += 1;
      options = nextOptions;
    }
    export function destroyDailyFocus() { destroyCount += 1; return true; }
    export function updateDailyFocusTodoOptions(items) { refreshes.push(items); }
    export function getDailyFocusSnapshot() {
      return { localDate: "2026-08-17", summary: { targetSessions: 2 }, timezone: "UTC" };
    }
    export function captured() {
      return { initializeCount, destroyCount, refreshes, options };
    }
  `);
  const sessionUrl = dataModule(`
    let initializeCount = 0;
    let destroyCount = 0;
    let refreshes = [];
    let selected = { selected: true, reason: "selected" };
    export function initializeFocusSession() { initializeCount += 1; }
    export function destroyFocusSession() { destroyCount += 1; return true; }
    export function isFocusSessionActive() { return false; }
    export function getFocusSessionSnapshot() {
      return { activeSession: null, selectedTodo: null, today: { sessions: 1 } };
    }
    export function selectFocusTodoForNextSession() { return selected; }
    export function updateFocusTodoOptions(items) { refreshes.push(items); }
    export function captured() {
      return { initializeCount, destroyCount, refreshes };
    }
  `);
  const alertsUrl = dataModule(`
    let initializeCount = 0;
    let destroyCount = 0;
    export function initializePomodoroAlerts() { initializeCount += 1; }
    export function destroyPomodoroAlerts() { destroyCount += 1; return true; }
    export function captured() { return { initializeCount, destroyCount }; }
  `);
  const soundscapeUrl = dataModule(`
    let initializeCount = 0;
    let destroyCount = 0;
    export function initializeFocusSoundscape() { initializeCount += 1; }
    export function destroyFocusSoundscape() { destroyCount += 1; return true; }
    export function captured() { return { initializeCount, destroyCount }; }
  `);
  const pomodoroUrl = dataModule(`
    let initializeCount = 0;
    let destroyCount = 0;
    let starts = [];
    export function initializePomodoro() { initializeCount += 1; }
    export function destroyPomodoro() { destroyCount += 1; return true; }
    export function startFocusPomodoro(request) {
      starts.push(request ?? null);
      return { started: true, reason: "started" };
    }
    export function cancelPomodoroAutoRunForTodo() { return false; }
    export function isPomodoroAutoRunActive() { return false; }
    export function isPomodoroAutoRunAwaitingBreak() { return false; }
    export function getPomodoroSnapshot() {
      return { mode: "focus", remainingSeconds: 1200, running: false };
    }
    export function captured() { return { initializeCount, destroyCount, starts }; }
  `);
  const source = await readFile(
    new URL(
      "../../src/interfaces/static/js/features/focus/index.js",
      import.meta.url,
    ),
    "utf8",
  );
  const featureUrl = dataModule(
    source
      .replace('"../../daily-focus.js"', JSON.stringify(dailyUrl))
      .replace('"../../focus-session.js"', JSON.stringify(sessionUrl))
      .replace(
        '"../../pomodoro-alerts.js?v=20260901-ux-refresh-1"',
        JSON.stringify(alertsUrl),
      )
      .replace(
        '"../../focus-soundscape.js?v=20261203-focus-audio-12"',
        JSON.stringify(soundscapeUrl),
      )
      .replace(
        '"../../pomodoro.js?v=20260815-focus-feature-1"',
        JSON.stringify(pomodoroUrl),
      ),
  );
  return {
    alerts: await import(alertsUrl),
    daily: await import(dailyUrl),
    featureModule: await import(featureUrl),
    pomodoro: await import(pomodoroUrl),
    session: await import(sessionUrl),
    soundscape: await import(soundscapeUrl),
  };
}

test("Focus feature owns one lifecycle without duplicate initialization", async () => {
  const fixture = await createFixture();
  const completionRequests = [];
  const feature = fixture.featureModule.createFocusFeature({
    onRequestTodoCompletion: (todoId) => completionRequests.push(todoId),
  });
  const mountElement = { dataset: {} };

  assert.equal(feature.id, "focus");
  assert.equal(feature.mountPoint, "#pomodoro");
  assert.equal(feature.initialize({ mountElement }), true);
  assert.equal(feature.initialize({ mountElement }), false);
  assert.equal(mountElement.dataset.featureView, "focus");
  assert.equal(fixture.daily.captured().initializeCount, 1);
  assert.equal(fixture.session.captured().initializeCount, 1);
  assert.equal(fixture.alerts.captured().initializeCount, 1);
  assert.equal(fixture.soundscape.captured().initializeCount, 1);
  assert.equal(fixture.pomodoro.captured().initializeCount, 1);
  assert.deepEqual(fixture.pomodoro.captured().starts, []);
  assert.deepEqual(completionRequests, []);

  const todos = [{ id: 7, title: "Viết báo cáo" }];
  assert.deepEqual(feature.refresh({ todos }), { options: todos });
  assert.deepEqual(fixture.daily.captured().refreshes, [todos]);
  assert.deepEqual(fixture.session.captured().refreshes, [todos]);
  assert.deepEqual(feature.snapshot(123), {
    dailyFocus: {
      localDate: "2026-08-17",
      summary: { targetSessions: 2 },
      timezone: "UTC",
    },
    focusSession: {
      activeSession: null,
      selectedTodo: null,
      today: { sessions: 1 },
    },
    pomodoro: { mode: "focus", remainingSeconds: 1200, running: false },
  });

  assert.equal(feature.destroy(), true);
  assert.equal(feature.destroy(), false);
  assert.equal("featureView" in mountElement.dataset, false);
  assert.equal(fixture.daily.captured().destroyCount, 1);
  assert.equal(fixture.session.captured().destroyCount, 1);
  assert.equal(fixture.alerts.captured().destroyCount, 1);
  assert.equal(fixture.soundscape.captured().destroyCount, 1);
  assert.equal(fixture.pomodoro.captured().destroyCount, 1);

  assert.equal(feature.initialize({ mountElement }), true);
  assert.equal(fixture.daily.captured().initializeCount, 2);
  assert.equal(fixture.pomodoro.captured().initializeCount, 2);
  assert.equal(fixture.soundscape.captured().initializeCount, 2);
});

test("Daily Focus start stays explicit and preserves the auto-run request", async () => {
  const fixture = await createFixture();
  const feature = fixture.featureModule.createFocusFeature();
  feature.initialize({ mountElement: { dataset: {} } });
  const request = {
    todoId: 9,
    autoRunFocusSessions: 3,
    autoRunId: "daily-run-nine",
  };

  assert.deepEqual(fixture.pomodoro.captured().starts, []);
  assert.deepEqual(
    fixture.daily.captured().options.onStartFocus(request),
    { started: true, reason: "started" },
  );
  assert.deepEqual(fixture.pomodoro.captured().starts, [{
    autoRunFocusSessions: 3,
    autoRunId: "daily-run-nine",
    autoRunTodoId: 9,
  }]);
});
