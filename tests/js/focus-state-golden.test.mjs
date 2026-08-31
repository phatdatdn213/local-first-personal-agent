import assert from "node:assert/strict";
import test from "node:test";

import {
  DAILY_FOCUS_GOLDEN_CASES,
  DAILY_NOW,
  FOCUS_NOW,
  FOCUS_SESSION_GOLDEN,
  POMODORO_GOLDEN_CASES,
  POMODORO_NOW,
  expectedDailyFocusState,
} from "./fixtures/focus-state-golden-fixtures.mjs";
import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const pomodoro = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/pomodoro-state.js",
    import.meta.url,
  ),
);
const focus = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/focus-session-state.js",
    import.meta.url,
  ),
);
const daily = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
);

test("Focus state compatibility facades preserve the exact public surface", () => {
  assert.deepEqual(Object.keys(pomodoro).sort(), [
    "COMPAT_POMODORO_STORAGE_KEY",
    "DEFAULT_POMODORO_CONFIG",
    "LEGACY_POMODORO_STORAGE_KEY",
    "POMODORO_MODES",
    "POMODORO_STATE_VERSION",
    "POMODORO_STORAGE_KEY",
    "PREVIOUS_POMODORO_STORAGE_KEY",
    "applyPomodoroConfig",
    "armPomodoroAutoRun",
    "cancelPomodoroAutoRun",
    "completePomodoroPhase",
    "createPomodoroState",
    "deterministicPomodoroPhaseId",
    "ensurePomodoroPhaseIdentity",
    "getPomodoroRemainingSeconds",
    "isPomodoroAutoRunActive",
    "isPomodoroAutoRunAwaitingBreak",
    "isPomodoroStateForCurrentDay",
    "normalizePomodoroConfig",
    "normalizePomodoroState",
    "parsePomodoroConfig",
    "pausePomodoro",
    "pomodoroAutoRunRemainingFocusSessions",
    "pomodoroLocalDateKey",
    "pomodoroModeDurationSeconds",
    "requestPomodoroAutoRunStopAfterCurrentSession",
    "resetPomodoroCycle",
    "resetPomodoroPhase",
    "shouldContinuePomodoroAutoRun",
    "skipPomodoroPhase",
    "startPomodoro",
  ]);
  assert.deepEqual(Object.keys(focus).sort(), [
    "FOCUS_SESSION_HISTORY_DAYS",
    "FOCUS_SESSION_HISTORY_LIMIT",
    "FOCUS_SESSION_STATE_VERSION",
    "FOCUS_SESSION_STORAGE_KEY",
    "abandonFocusSession",
    "beginFocusSession",
    "completeFocusSession",
    "createFocusSessionState",
    "normalizeFocusSessionState",
    "reconcileFocusTodoSelection",
    "selectFocusTodo",
    "summarizeFocusHistory",
  ]);
  assert.deepEqual(Object.keys(daily).sort(), [
    "COMPAT_DAILY_FOCUS_STORAGE_KEY",
    "DAILY_FOCUS_DAY_LIMIT",
    "DAILY_FOCUS_OUTCOMES",
    "DAILY_FOCUS_PHASE_LIMIT",
    "DAILY_FOCUS_RETENTION_DAYS",
    "DAILY_FOCUS_RUN_LIMIT_PER_DAY",
    "DAILY_FOCUS_STATE_VERSION",
    "DAILY_FOCUS_STORAGE_KEY",
    "LEGACY_DAILY_FOCUS_STORAGE_KEY",
    "PREVIOUS_DAILY_FOCUS_STORAGE_KEY",
    "allocateDailyFocusRun",
    "checkInDailyFocusCompletion",
    "closeDailyFocusDay",
    "completeDailyFocusRunBreak",
    "createDailyFocusState",
    "currentBrowserTimezone",
    "endIncompleteDailyFocusRun",
    "findDailyFocusDay",
    "findIncompleteDailyFocusRun",
    "localDateForTimestamp",
    "mergeDailyFocusStates",
    "normalizeDailyFocusState",
    "oldestPendingDailyFocusCredit",
    "pendingDailyFocusCredit",
    "recordDailyFocusCompletion",
    "setDailyFocusPlan",
    "summarizeDailyFocusDay",
    "updateDailyFocusNextAction",
  ]);
});

for (const fixture of POMODORO_GOLDEN_CASES) {
  test(`Pomodoro golden normalization: ${fixture.name}`, () => {
    assert.deepEqual(
      pomodoro.normalizePomodoroState(fixture.input, POMODORO_NOW),
      fixture.expected,
    );
  });
}

test("Pomodoro deterministic transition identity stays frozen", () => {
  const armed = pomodoro.armPomodoroAutoRun(
    pomodoro.createPomodoroState(undefined, POMODORO_NOW),
    { runId: "golden-run", todoId: 7, focusSessions: 2 },
    POMODORO_NOW,
  );
  assert.equal(
    pomodoro.deterministicPomodoroPhaseId(
      armed,
      pomodoro.POMODORO_MODES.focus,
      POMODORO_NOW,
    ),
    "auto-1kcbhkc-focus-1",
  );
  const completed = pomodoro.completePomodoroPhase(armed, POMODORO_NOW);
  assert.deepEqual(
    {
      completedMode: completed.completedMode,
      nextMode: completed.nextMode,
      completedFocusSessions: completed.state.completedFocusSessions,
      awaitingBreak: completed.state.autoRun?.awaitingBreak,
      remainingSeconds: completed.state.remainingSeconds,
    },
    {
      completedMode: "focus",
      nextMode: "short_break",
      completedFocusSessions: 1,
      awaitingBreak: true,
      remainingSeconds: 300,
    },
  );
});

test("Focus Session golden normalization stays frozen", () => {
  assert.deepEqual(
    focus.normalizeFocusSessionState(FOCUS_SESSION_GOLDEN.input, FOCUS_NOW),
    FOCUS_SESSION_GOLDEN.expected,
  );
});

test("Focus Session completion and summary stay frozen", () => {
  const completedAt = FOCUS_NOW + 60_000;
  const completed = focus.completeFocusSession(
    FOCUS_SESSION_GOLDEN.expected,
    completedAt,
    completedAt,
  );
  assert.equal(completed.record.id, "focus-active");
  assert.deepEqual(
    focus.summarizeFocusHistory(
      completed.state,
      FOCUS_NOW - 180_000,
      completedAt + 1,
    ),
    { sessions: 2, durationSeconds: 120 },
  );
});

for (const fixture of DAILY_FOCUS_GOLDEN_CASES) {
  test(`Daily Focus golden normalization: ${fixture.name}`, () => {
    assert.deepEqual(
      daily.normalizeDailyFocusState(fixture.input, DAILY_NOW),
      expectedDailyFocusState(
        fixture.expectedRunId,
        fixture.expectedBreakId,
      ),
    );
  });
}

test("Daily Focus deterministic report stays frozen", () => {
  const fixture = DAILY_FOCUS_GOLDEN_CASES[1];
  const state = daily.normalizeDailyFocusState(fixture.input, DAILY_NOW);
  assert.deepEqual(
    daily.summarizeDailyFocusDay(
      state,
      "2026-08-15",
      "Asia/Ho_Chi_Minh",
      DAILY_NOW,
    ),
    {
      localDate: "2026-08-15",
      timezone: "Asia/Ho_Chi_Minh",
      plan: state.days[0].plan,
      close: null,
      sessions: 1,
      plannedSessions: 1,
      targetSessions: 2,
      currentRun: {
        ...state.days[0].runs[0],
        completedSessions: 1,
        effectiveTargetSessions: 2,
        remainingSessions: 1,
        endedEarly: false,
        abandonedSessions: 0,
      },
      runs: [
        {
          ...state.days[0].runs[0],
          completedSessions: 1,
          effectiveTargetSessions: 2,
          remainingSessions: 1,
          endedEarly: false,
          abandonedSessions: 0,
        },
      ],
      endedRuns: 0,
      abandonedSessions: 0,
      durationSeconds: 60,
      checkedIn: 1,
      pendingCheckIns: 0,
      metTarget: false,
    },
  );
});
