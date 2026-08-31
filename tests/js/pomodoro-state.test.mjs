import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const sourcePath = new URL(
  "../../src/interfaces/static/js/pomodoro-state.js",
  import.meta.url,
);
const pomodoro = await importModuleGraph(sourcePath);

const {
  DEFAULT_POMODORO_CONFIG,
  COMPAT_POMODORO_STORAGE_KEY,
  LEGACY_POMODORO_STORAGE_KEY,
  POMODORO_MODES,
  POMODORO_STORAGE_KEY,
  POMODORO_STATE_VERSION,
  PREVIOUS_POMODORO_STORAGE_KEY,
  applyPomodoroConfig,
  armPomodoroAutoRun,
  cancelPomodoroAutoRun,
  completePomodoroPhase,
  createPomodoroState,
  deterministicPomodoroPhaseId,
  ensurePomodoroPhaseIdentity,
  getPomodoroRemainingSeconds,
  isPomodoroAutoRunActive,
  isPomodoroAutoRunAwaitingBreak,
  isPomodoroStateForCurrentDay,
  normalizePomodoroState,
  parsePomodoroConfig,
  pausePomodoro,
  pomodoroAutoRunRemainingFocusSessions,
  pomodoroLocalDateKey,
  resetPomodoroCycle,
  resetPomodoroPhase,
  requestPomodoroAutoRunStopAfterCurrentSession,
  shouldContinuePomodoroAutoRun,
  skipPomodoroPhase,
  startPomodoro,
} = pomodoro;

const FIXED_NOW = new Date(2026, 6, 28, 10, 0, 0).getTime();
const NEXT_DAY = new Date(2026, 6, 29, 10, 0, 0).getTime();

function createFixedState(config = DEFAULT_POMODORO_CONFIG) {
  return createPomodoroState(config, FIXED_NOW);
}

test("creates the documented 25/5/15/4 default state", () => {
  const state = createFixedState();

  assert.deepEqual(state.config, DEFAULT_POMODORO_CONFIG);
  assert.equal(state.version, POMODORO_STATE_VERSION);
  assert.equal(state.cycleDate, pomodoroLocalDateKey(FIXED_NOW));
  assert.equal(POMODORO_STORAGE_KEY, "tro-li-pomodoro-state-v4");
  assert.equal(
    PREVIOUS_POMODORO_STORAGE_KEY,
    "tro-li-pomodoro-state-v3",
  );
  assert.equal(
    COMPAT_POMODORO_STORAGE_KEY,
    "tro-li-pomodoro-state-v2",
  );
  assert.equal(
    LEGACY_POMODORO_STORAGE_KEY,
    "tro-li-pomodoro-state-v1",
  );
  assert.equal(state.mode, POMODORO_MODES.focus);
  assert.equal(state.running, false);
  assert.equal(state.remainingSeconds, 25 * 60);
  assert.equal(state.endsAt, null);
  assert.equal(state.phaseId, null);
  assert.equal(state.phaseStartedAt, null);
  assert.equal(state.completedFocusSessions, 0);
  assert.equal(state.autoRun, null);
});

test("validates config without coercing blank, boolean, or array values", () => {
  assert.deepEqual(
    parsePomodoroConfig({
      focusMinutes: "30",
      shortBreakMinutes: "6",
      longBreakMinutes: "20",
      longBreakEvery: "3",
    }),
    {
      focusMinutes: 30,
      shortBreakMinutes: 6,
      longBreakMinutes: 20,
      longBreakEvery: 3,
    },
  );
  assert.equal(
    parsePomodoroConfig({
      focusMinutes: "",
      shortBreakMinutes: 5,
      longBreakMinutes: 15,
      longBreakEvery: 4,
    }),
    null,
  );
  assert.equal(
    parsePomodoroConfig({
      focusMinutes: true,
      shortBreakMinutes: 5,
      longBreakMinutes: 15,
      longBreakEvery: 4,
    }),
    null,
  );
  assert.equal(
    parsePomodoroConfig({
      focusMinutes: [25],
      shortBreakMinutes: 5,
      longBreakMinutes: 15,
      longBreakEvery: 4,
    }),
    null,
  );
});

test("uses an absolute deadline and preserves phase identity when paused", () => {
  const running = startPomodoro(
    createFixedState(),
    FIXED_NOW,
    "phase-1",
  );

  assert.equal(running.running, true);
  assert.equal(running.endsAt, FIXED_NOW + 25 * 60 * 1000);
  assert.equal(running.phaseId, "phase-1");
  assert.equal(running.phaseStartedAt, FIXED_NOW);
  assert.equal(
    getPomodoroRemainingSeconds(running, FIXED_NOW + 10_000),
    25 * 60 - 10,
  );

  const paused = pausePomodoro(running, FIXED_NOW + 10_000);
  assert.equal(paused.running, false);
  assert.equal(paused.remainingSeconds, 25 * 60 - 10);
  assert.equal(paused.endsAt, null);
  assert.equal(paused.phaseId, "phase-1");

  const resumed = startPomodoro(
    paused,
    FIXED_NOW + 20_000,
    "phase-should-not-replace",
  );
  assert.equal(resumed.phaseId, "phase-1");
  assert.equal(resumed.phaseStartedAt, FIXED_NOW);
});

test("reset restores the current phase without changing the cycle count", () => {
  const paused = {
    ...createFixedState(),
    remainingSeconds: 42,
    completedFocusSessions: 2,
  };
  const reset = resetPomodoroPhase(paused);

  assert.equal(reset.mode, POMODORO_MODES.focus);
  assert.equal(reset.remainingSeconds, 25 * 60);
  assert.equal(reset.completedFocusSessions, 2);
  assert.equal(reset.running, false);
  assert.equal(reset.phaseId, null);
});

test("skip never counts focus completion and moves breaks back to focus", () => {
  const skippedFocus = skipPomodoroPhase(createFixedState(), FIXED_NOW);

  assert.equal(skippedFocus.completedMode, POMODORO_MODES.focus);
  assert.equal(skippedFocus.nextMode, POMODORO_MODES.shortBreak);
  assert.equal(skippedFocus.state.completedFocusSessions, 0);
  assert.equal(skippedFocus.state.running, false);

  const skippedBreak = skipPomodoroPhase(
    skippedFocus.state,
    FIXED_NOW,
  );
  assert.equal(skippedBreak.completedMode, POMODORO_MODES.shortBreak);
  assert.equal(skippedBreak.nextMode, POMODORO_MODES.focus);
  assert.equal(skippedBreak.state.completedFocusSessions, 0);
});

test("natural focus completion counts once and schedules every fourth long break", () => {
  const fourthFocus = {
    ...createFixedState(),
    completedFocusSessions: 3,
  };
  const transition = completePomodoroPhase(fourthFocus, FIXED_NOW);

  assert.equal(transition.completedMode, POMODORO_MODES.focus);
  assert.equal(transition.nextMode, POMODORO_MODES.longBreak);
  assert.equal(transition.state.completedFocusSessions, 4);
  assert.equal(transition.state.remainingSeconds, 15 * 60);
  assert.equal(transition.state.running, false);
  assert.equal(transition.state.phaseId, null);

  const afterBreak = completePomodoroPhase(transition.state, FIXED_NOW);
  assert.equal(afterBreak.completedMode, POMODORO_MODES.longBreak);
  assert.equal(afterBreak.nextMode, POMODORO_MODES.focus);
  assert.equal(afterBreak.state.completedFocusSessions, 4);
});

test("auto-run persists an exact focus budget across focus and break phases", () => {
  const armed = armPomodoroAutoRun(
    { ...createFixedState(), completedFocusSessions: 5 },
    { runId: "plan-1", todoId: 7, focusSessions: 3 },
    FIXED_NOW,
  );

  assert.ok(armed);
  assert.deepEqual(armed.autoRun, {
    runId: "plan-1",
    todoId: 7,
    cycleDate: pomodoroLocalDateKey(FIXED_NOW),
    stopAfterFocusCount: 8,
    awaitingBreak: false,
    suspended: false,
  });
  assert.equal(isPomodoroAutoRunActive(armed, FIXED_NOW), true);
  assert.equal(shouldContinuePomodoroAutoRun(armed, FIXED_NOW), true);
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(armed, FIXED_NOW),
    3,
  );

  const firstFocus = completePomodoroPhase(armed, FIXED_NOW);
  assert.equal(firstFocus.reachedAutoRunTarget, false);
  assert.equal(firstFocus.state.mode, POMODORO_MODES.shortBreak);
  assert.equal(firstFocus.state.autoRun.awaitingBreak, true);
  assert.equal(
    isPomodoroAutoRunAwaitingBreak(firstFocus.state, FIXED_NOW),
    true,
  );
  assert.equal(firstFocus.state.completedFocusSessions, 6);
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(firstFocus.state, FIXED_NOW),
    2,
  );

  const firstBreak = completePomodoroPhase(firstFocus.state, FIXED_NOW);
  assert.equal(firstBreak.state.mode, POMODORO_MODES.focus);
  assert.equal(firstBreak.state.autoRun.awaitingBreak, false);
  assert.equal(firstBreak.state.completedFocusSessions, 6);
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(firstBreak.state, FIXED_NOW),
    2,
  );

  const secondFocus = completePomodoroPhase(firstBreak.state, FIXED_NOW);
  const secondBreak = completePomodoroPhase(secondFocus.state, FIXED_NOW);
  const finalFocus = completePomodoroPhase(secondBreak.state, FIXED_NOW);
  assert.equal(finalFocus.reachedAutoRunTarget, false);
  assert.equal(finalFocus.state.completedFocusSessions, 8);
  assert.equal(finalFocus.state.mode, POMODORO_MODES.longBreak);
  assert.equal(finalFocus.state.autoRun.awaitingBreak, true);
  assert.equal(finalFocus.state.running, false);
  assert.notEqual(finalFocus.state.autoRun, null);
  assert.equal(isPomodoroAutoRunActive(finalFocus.state, FIXED_NOW), true);
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(finalFocus.state, FIXED_NOW),
    0,
  );

  const finalBreak = completePomodoroPhase(finalFocus.state, FIXED_NOW);
  assert.equal(finalBreak.completedMode, POMODORO_MODES.longBreak);
  assert.equal(finalBreak.reachedAutoRunTarget, true);
  assert.equal(finalBreak.state.mode, POMODORO_MODES.focus);
  assert.equal(finalBreak.state.autoRun, null);
  assert.equal(isPomodoroAutoRunActive(finalBreak.state, FIXED_NOW), false);
});

test("normalization retains the final break needed to complete an auto-run session", () => {
  const armed = armPomodoroAutoRun(
    createFixedState(),
    { runId: "final-break", todoId: 7, focusSessions: 1 },
    FIXED_NOW,
  );
  const finalBreak = completePomodoroPhase(armed, FIXED_NOW).state;
  const restored = normalizePomodoroState(
    structuredClone(finalBreak),
    FIXED_NOW,
  );

  assert.equal(restored.mode, POMODORO_MODES.shortBreak);
  assert.equal(restored.completedFocusSessions, 1);
  assert.notEqual(restored.autoRun, null);
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(restored, FIXED_NOW),
    0,
  );
});

test("pausing suspends auto-run and starting resumes the same budget", () => {
  const armed = armPomodoroAutoRun(
    createFixedState(),
    { runId: "plan-pause", todoId: 9, focusSessions: 4 },
    FIXED_NOW,
  );
  const running = startPomodoro(
    armed,
    FIXED_NOW,
    deterministicPomodoroPhaseId(armed, POMODORO_MODES.focus, FIXED_NOW),
  );
  const paused = pausePomodoro(running, FIXED_NOW + 10_000);

  assert.equal(paused.autoRun.suspended, true);
  assert.equal(isPomodoroAutoRunActive(paused, FIXED_NOW + 10_000), true);
  assert.equal(
    shouldContinuePomodoroAutoRun(paused, FIXED_NOW + 10_000),
    false,
  );
  assert.equal(
    pomodoroAutoRunRemainingFocusSessions(paused, FIXED_NOW + 10_000),
    4,
  );

  const resumed = startPomodoro(paused, FIXED_NOW + 20_000, "replacement");
  assert.equal(resumed.autoRun.suspended, false);
  assert.equal(
    shouldContinuePomodoroAutoRun(resumed, FIXED_NOW + 20_000),
    true,
  );
  assert.equal(resumed.phaseId, running.phaseId);
});

test("automatic phase IDs are stable per run, mode, and focus ordinal", () => {
  const armed = armPomodoroAutoRun(
    { ...createFixedState(), completedFocusSessions: 2 },
    { runId: "same-run-in-every-tab", todoId: 7, focusSessions: 2 },
    FIXED_NOW,
  );
  const focusId = deterministicPomodoroPhaseId(
    armed,
    POMODORO_MODES.focus,
    FIXED_NOW,
  );
  const duplicateFocusId = deterministicPomodoroPhaseId(
    structuredClone(armed),
    POMODORO_MODES.focus,
    FIXED_NOW,
  );
  const breakId = deterministicPomodoroPhaseId(
    armed,
    POMODORO_MODES.shortBreak,
    FIXED_NOW,
  );

  assert.equal(focusId, duplicateFocusId);
  assert.notEqual(focusId, breakId);
  assert.ok(focusId.length <= 128);
  assert.equal(
    deterministicPomodoroPhaseId(armed, "invalid", FIXED_NOW),
    null,
  );
  assert.equal(
    deterministicPomodoroPhaseId(createFixedState(), POMODORO_MODES.focus),
    null,
  );
});

test("manual lifecycle divergence and a day boundary cancel auto-run", () => {
  const armed = armPomodoroAutoRun(
    createFixedState(),
    { runId: "plan-cancel", todoId: 7, focusSessions: 2 },
    FIXED_NOW,
  );
  assert.equal(skipPomodoroPhase(armed, FIXED_NOW).state.autoRun, null);
  assert.equal(resetPomodoroPhase(armed, FIXED_NOW).autoRun, null);
  assert.equal(resetPomodoroCycle(armed, FIXED_NOW).autoRun, null);
  assert.equal(
    applyPomodoroConfig(
      armed,
      {
        focusMinutes: 30,
        shortBreakMinutes: 5,
        longBreakMinutes: 15,
        longBreakEvery: 4,
      },
      FIXED_NOW,
    ).autoRun,
    null,
  );
  assert.equal(cancelPomodoroAutoRun(armed, FIXED_NOW).autoRun, null);
  assert.equal(normalizePomodoroState(armed, NEXT_DAY).autoRun, null);
});

test("an unavailable Todo lets the current focus-break session finish", () => {
  const armed = armPomodoroAutoRun(
    createFixedState(),
    { runId: "todo-unavailable", todoId: 7, focusSessions: 3 },
    FIXED_NOW,
  );
  const runningFocus = startPomodoro(
    armed,
    FIXED_NOW,
    "focus-before-todo-completion",
  );
  const stopAfterFocus = requestPomodoroAutoRunStopAfterCurrentSession(
    runningFocus,
    FIXED_NOW,
  );
  assert.equal(stopAfterFocus.autoRun.stopAfterFocusCount, 1);

  const afterFocus = completePomodoroPhase(
    stopAfterFocus,
    FIXED_NOW + 25 * 60 * 1000,
  ).state;
  assert.equal(afterFocus.autoRun.awaitingBreak, true);
  const stopDuringBreak = requestPomodoroAutoRunStopAfterCurrentSession(
    afterFocus,
    FIXED_NOW + 25 * 60 * 1000,
  );
  assert.equal(stopDuringBreak.autoRun.stopAfterFocusCount, 1);
  const afterBreak = completePomodoroPhase(
    stopDuringBreak,
    FIXED_NOW + 30 * 60 * 1000,
  ).state;
  assert.equal(afterBreak.autoRun, null);
  assert.equal(afterBreak.mode, POMODORO_MODES.focus);

  assert.equal(
    requestPomodoroAutoRunStopAfterCurrentSession(
      createFixedState(),
      FIXED_NOW,
    ),
    null,
  );
});

test("auto-run validation fails closed", () => {
  assert.equal(
    armPomodoroAutoRun(
      createFixedState(),
      { runId: "plan", todoId: 7, focusSessions: 5 },
      FIXED_NOW,
    ),
    null,
  );
  assert.equal(
    armPomodoroAutoRun(
      createFixedState(),
      { runId: "plan", todoId: "7", focusSessions: 2 },
      FIXED_NOW,
    ),
    null,
  );
  const malformed = normalizePomodoroState(
    {
      ...createFixedState(),
      autoRun: {
        runId: "plan",
        todoId: 7,
        cycleDate: pomodoroLocalDateKey(FIXED_NOW),
        stopAfterFocusCount: "2",
        suspended: false,
      },
    },
    FIXED_NOW,
  );
  assert.equal(malformed.autoRun, null);

  const invalidAwaitingBreak = normalizePomodoroState(
    {
      ...createFixedState(),
      autoRun: {
        runId: "plan",
        todoId: 7,
        cycleDate: pomodoroLocalDateKey(FIXED_NOW),
        stopAfterFocusCount: 2,
        awaitingBreak: true,
        suspended: false,
      },
    },
    FIXED_NOW,
  );
  assert.equal(invalidAwaitingBreak.autoRun, null);

  const missingAwaitingBreak = normalizePomodoroState(
    {
      ...createFixedState(),
      autoRun: {
        runId: "plan",
        todoId: 7,
        cycleDate: pomodoroLocalDateKey(FIXED_NOW),
        stopAfterFocusCount: 2,
        suspended: false,
      },
    },
    FIXED_NOW,
  );
  assert.equal(missingAwaitingBreak.autoRun, null);
});

test("corrupt, wrong-version, and unsafe future states fail closed", () => {
  const fresh = createFixedState();
  assert.deepEqual(normalizePomodoroState(null, FIXED_NOW), fresh);
  assert.deepEqual(normalizePomodoroState([], FIXED_NOW), fresh);
  assert.deepEqual(
    normalizePomodoroState({ version: 999 }, FIXED_NOW),
    fresh,
  );

  const unsafeFuture = normalizePomodoroState(
    {
      ...fresh,
      running: true,
      endsAt: FIXED_NOW + (25 * 60 + 1) * 1000,
    },
    FIXED_NOW,
  );
  assert.equal(unsafeFuture.running, false);
  assert.equal(unsafeFuture.endsAt, null);
  assert.equal(unsafeFuture.remainingSeconds, 25 * 60);
});

test("an expired reload transitions once into a paused next phase", () => {
  const now = Date.now();
  const expired = normalizePomodoroState(
    {
      ...createPomodoroState(undefined, now),
      running: true,
      endsAt: now - 1_000,
    },
    now,
  );

  assert.equal(expired.running, true);
  assert.equal(getPomodoroRemainingSeconds(expired, now), 0);

  const transition = completePomodoroPhase(expired, now);
  assert.equal(transition.state.mode, POMODORO_MODES.shortBreak);
  assert.equal(transition.state.completedFocusSessions, 1);
  assert.equal(transition.state.running, false);
  assert.equal(transition.state.remainingSeconds, 5 * 60);
});

test("adds a stable identity to a legacy running phase", () => {
  const legacy = {
    ...createFixedState(),
    running: true,
    endsAt: FIXED_NOW + 20 * 60 * 1000,
    remainingSeconds: 20 * 60,
  };
  const identified = ensurePomodoroPhaseIdentity(
    legacy,
    "legacy-phase",
    FIXED_NOW,
  );

  assert.equal(identified.phaseId, "legacy-phase");
  assert.equal(
    identified.phaseStartedAt,
    FIXED_NOW - 5 * 60 * 1000,
  );
});

test("infers elapsed time when resuming a legacy paused partial phase", () => {
  const legacyPaused = {
    ...createFixedState(),
    remainingSeconds: 10 * 60,
  };
  const resumed = startPomodoro(
    legacyPaused,
    FIXED_NOW,
    "legacy-paused-phase",
  );

  assert.equal(resumed.endsAt, FIXED_NOW + 10 * 60 * 1000);
  assert.equal(resumed.phaseId, "legacy-paused-phase");
  assert.equal(
    resumed.phaseStartedAt,
    FIXED_NOW - 15 * 60 * 1000,
  );
});

test("applying settings resets only the current phase and cycle reset is explicit", () => {
  const state = {
    ...createFixedState(),
    completedFocusSessions: 2,
    remainingSeconds: 40,
  };
  const updated = applyPomodoroConfig(state, {
    focusMinutes: "40",
    shortBreakMinutes: "8",
    longBreakMinutes: "25",
    longBreakEvery: "3",
  }, FIXED_NOW);

  assert.ok(updated);
  assert.equal(updated.remainingSeconds, 40 * 60);
  assert.equal(updated.completedFocusSessions, 2);
  assert.equal(updated.running, false);
  assert.equal(
    applyPomodoroConfig(state, {
      focusMinutes: 0,
      shortBreakMinutes: 8,
      longBreakMinutes: 25,
      longBreakEvery: 3,
    }, FIXED_NOW),
    null,
  );

  const reset = resetPomodoroCycle(updated, FIXED_NOW);
  assert.deepEqual(reset.config, updated.config);
  assert.equal(reset.mode, POMODORO_MODES.focus);
  assert.equal(reset.completedFocusSessions, 0);
  assert.equal(reset.remainingSeconds, 40 * 60);
});

test("migrates v2 without losing current cycle progress", () => {
  const migrated = normalizePomodoroState(
    {
      ...createFixedState(),
      version: 2,
      completedFocusSessions: 2,
      remainingSeconds: 10 * 60,
    },
    FIXED_NOW,
  );

  assert.equal(migrated.version, 4);
  assert.equal(migrated.completedFocusSessions, 2);
  assert.equal(migrated.remainingSeconds, 10 * 60);
  assert.equal(migrated.autoRun, null);
});

test("migrates a legacy v1 state into a fresh current-day cycle", () => {
  const migrated = normalizePomodoroState(
    {
      version: 1,
      mode: POMODORO_MODES.longBreak,
      running: true,
      completedFocusSessions: 3,
      config: {
        focusMinutes: 40,
        shortBreakMinutes: 8,
        longBreakMinutes: 25,
        longBreakEvery: 3,
      },
    },
    FIXED_NOW,
  );

  assert.equal(migrated.version, 4);
  assert.equal(migrated.cycleDate, pomodoroLocalDateKey(FIXED_NOW));
  assert.equal(migrated.mode, POMODORO_MODES.focus);
  assert.equal(migrated.running, false);
  assert.equal(migrated.completedFocusSessions, 0);
  assert.equal(migrated.remainingSeconds, 40 * 60);
  assert.equal(migrated.config.longBreakEvery, 3);
});

test("detects a local day boundary without discarding the old state early", () => {
  const yesterday = {
    ...createFixedState(),
    completedFocusSessions: 3,
  };
  const normalized = normalizePomodoroState(yesterday, NEXT_DAY);

  assert.equal(normalized.completedFocusSessions, 3);
  assert.equal(normalized.cycleDate, pomodoroLocalDateKey(FIXED_NOW));
  assert.equal(isPomodoroStateForCurrentDay(normalized, NEXT_DAY), false);

  const reset = resetPomodoroCycle(normalized, NEXT_DAY);
  assert.equal(reset.cycleDate, pomodoroLocalDateKey(NEXT_DAY));
  assert.equal(reset.completedFocusSessions, 0);
  assert.equal(reset.mode, POMODORO_MODES.focus);
  assert.deepEqual(reset.config, yesterday.config);
  assert.equal(isPomodoroStateForCurrentDay(reset, NEXT_DAY), true);
});

test("pause and resume on the same local day preserve the cycle count", () => {
  const running = startPomodoro(
    {
      ...createFixedState(),
      completedFocusSessions: 2,
    },
    FIXED_NOW,
    "same-day-phase",
  );
  const paused = pausePomodoro(running, FIXED_NOW + 10_000);
  const resumed = startPomodoro(
    paused,
    FIXED_NOW + 20_000,
    "replacement-id",
  );

  assert.equal(paused.completedFocusSessions, 2);
  assert.equal(resumed.completedFocusSessions, 2);
  assert.equal(resumed.phaseId, "same-day-phase");
  assert.equal(resumed.cycleDate, pomodoroLocalDateKey(FIXED_NOW));
});
