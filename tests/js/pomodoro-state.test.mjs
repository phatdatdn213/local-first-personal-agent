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
  POMODORO_MODES,
  POMODORO_STATE_VERSION,
  applyPomodoroConfig,
  completePomodoroPhase,
  createPomodoroState,
  ensurePomodoroPhaseIdentity,
  getPomodoroRemainingSeconds,
  normalizePomodoroState,
  parsePomodoroConfig,
  pausePomodoro,
  resetPomodoroCycle,
  resetPomodoroPhase,
  skipPomodoroPhase,
  startPomodoro,
} = pomodoro;

const FIXED_NOW = 1_800_000_000_000;

test("creates the documented 25/5/15/4 default state", () => {
  const state = createPomodoroState();

  assert.deepEqual(state.config, DEFAULT_POMODORO_CONFIG);
  assert.equal(state.version, POMODORO_STATE_VERSION);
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
    createPomodoroState(),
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
    ...createPomodoroState(),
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
  const skippedFocus = skipPomodoroPhase(createPomodoroState());

  assert.equal(skippedFocus.completedMode, POMODORO_MODES.focus);
  assert.equal(skippedFocus.nextMode, POMODORO_MODES.shortBreak);
  assert.equal(skippedFocus.state.completedFocusSessions, 0);
  assert.equal(skippedFocus.state.running, false);

  const skippedBreak = skipPomodoroPhase(skippedFocus.state);
  assert.equal(skippedBreak.completedMode, POMODORO_MODES.shortBreak);
  assert.equal(skippedBreak.nextMode, POMODORO_MODES.focus);
  assert.equal(skippedBreak.state.completedFocusSessions, 0);
});

test("natural focus completion counts once and schedules every fourth long break", () => {
  const fourthFocus = {
    ...createPomodoroState(),
    completedFocusSessions: 3,
  };
  const transition = completePomodoroPhase(fourthFocus);

  assert.equal(transition.completedMode, POMODORO_MODES.focus);
  assert.equal(transition.nextMode, POMODORO_MODES.longBreak);
  assert.equal(transition.state.completedFocusSessions, 4);
  assert.equal(transition.state.remainingSeconds, 15 * 60);
  assert.equal(transition.state.running, false);
  assert.equal(transition.state.phaseId, null);

  const afterBreak = completePomodoroPhase(transition.state);
  assert.equal(afterBreak.completedMode, POMODORO_MODES.longBreak);
  assert.equal(afterBreak.nextMode, POMODORO_MODES.focus);
  assert.equal(afterBreak.state.completedFocusSessions, 4);
});

test("corrupt, wrong-version, and unsafe future states fail closed", () => {
  assert.deepEqual(normalizePomodoroState(null, FIXED_NOW), createPomodoroState());
  assert.deepEqual(normalizePomodoroState([], FIXED_NOW), createPomodoroState());
  assert.deepEqual(
    normalizePomodoroState({ version: 999 }, FIXED_NOW),
    createPomodoroState(),
  );

  const unsafeFuture = normalizePomodoroState(
    {
      ...createPomodoroState(),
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
  const expired = normalizePomodoroState(
    {
      ...createPomodoroState(),
      running: true,
      endsAt: Date.now() - 1_000,
    },
    Date.now(),
  );

  assert.equal(expired.running, true);
  assert.equal(getPomodoroRemainingSeconds(expired), 0);

  const transition = completePomodoroPhase(expired);
  assert.equal(transition.state.mode, POMODORO_MODES.shortBreak);
  assert.equal(transition.state.completedFocusSessions, 1);
  assert.equal(transition.state.running, false);
  assert.equal(transition.state.remainingSeconds, 5 * 60);
});

test("adds a stable identity to a legacy running phase", () => {
  const legacy = {
    ...createPomodoroState(),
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
    ...createPomodoroState(),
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
    ...createPomodoroState(),
    completedFocusSessions: 2,
    remainingSeconds: 40,
  };
  const updated = applyPomodoroConfig(state, {
    focusMinutes: "40",
    shortBreakMinutes: "8",
    longBreakMinutes: "25",
    longBreakEvery: "3",
  });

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
    }),
    null,
  );

  const reset = resetPomodoroCycle(updated);
  assert.deepEqual(reset.config, updated.config);
  assert.equal(reset.mode, POMODORO_MODES.focus);
  assert.equal(reset.completedFocusSessions, 0);
  assert.equal(reset.remainingSeconds, 40 * 60);
});
