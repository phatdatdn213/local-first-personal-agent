import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const sourcePath = new URL(
  "../../src/interfaces/static/js/pomodoro-state.js",
  import.meta.url,
);
const source = await readFile(sourcePath, "utf8");
const pomodoro = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const {
  DEFAULT_POMODORO_CONFIG,
  LEGACY_POMODORO_STORAGE_KEY,
  POMODORO_MODES,
  POMODORO_STORAGE_KEY,
  POMODORO_STATE_VERSION,
  applyPomodoroConfig,
  completePomodoroPhase,
  createPomodoroState,
  ensurePomodoroPhaseIdentity,
  getPomodoroRemainingSeconds,
  isPomodoroStateForCurrentDay,
  normalizePomodoroState,
  parsePomodoroConfig,
  pausePomodoro,
  pomodoroLocalDateKey,
  resetPomodoroCycle,
  resetPomodoroPhase,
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
  assert.equal(POMODORO_STORAGE_KEY, "tro-li-pomodoro-state-v2");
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

  assert.equal(migrated.version, 2);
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
