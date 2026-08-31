export const POMODORO_NOW = new Date(2026, 7, 15, 10, 0, 0).getTime();
export const POMODORO_CYCLE_DATE = "2026-08-15";
export const POMODORO_CONFIG = Object.freeze({
  focusMinutes: 25,
  shortBreakMinutes: 5,
  longBreakMinutes: 15,
  longBreakEvery: 4,
});

export const POMODORO_GOLDEN_CASES = Object.freeze([
  {
    name: "legacy-v1-config",
    input: {
      version: 1,
      config: {
        focusMinutes: 40,
        shortBreakMinutes: 8,
        longBreakMinutes: 20,
        longBreakEvery: 3,
      },
    },
    expected: {
      version: 4,
      cycleDate: POMODORO_CYCLE_DATE,
      mode: "focus",
      running: false,
      remainingSeconds: 2_400,
      endsAt: null,
      phaseId: null,
      phaseStartedAt: null,
      completedFocusSessions: 0,
      autoRun: null,
      config: {
        focusMinutes: 40,
        shortBreakMinutes: 8,
        longBreakMinutes: 20,
        longBreakEvery: 3,
      },
    },
  },
  {
    name: "previous-v3-active-break",
    input: {
      version: 3,
      cycleDate: POMODORO_CYCLE_DATE,
      mode: "short_break",
      running: false,
      remainingSeconds: 120,
      endsAt: null,
      phaseId: "break-1",
      phaseStartedAt: POMODORO_NOW - 60_000,
      completedFocusSessions: 1,
      autoRun: {
        runId: "golden-run",
        todoId: 7,
        cycleDate: POMODORO_CYCLE_DATE,
        stopAfterFocusCount: 3,
        suspended: true,
      },
      config: POMODORO_CONFIG,
    },
    expected: {
      version: 4,
      cycleDate: POMODORO_CYCLE_DATE,
      mode: "short_break",
      running: false,
      remainingSeconds: 120,
      endsAt: null,
      phaseId: "break-1",
      phaseStartedAt: POMODORO_NOW - 60_000,
      completedFocusSessions: 1,
      autoRun: {
        runId: "golden-run",
        todoId: 7,
        cycleDate: POMODORO_CYCLE_DATE,
        stopAfterFocusCount: 3,
        awaitingBreak: true,
        suspended: true,
      },
      config: POMODORO_CONFIG,
    },
  },
  {
    name: "current-v4-running-focus",
    input: {
      version: 4,
      cycleDate: POMODORO_CYCLE_DATE,
      mode: "focus",
      running: true,
      remainingSeconds: 1_500,
      endsAt: POMODORO_NOW + 90_000,
      phaseId: "focus-1",
      phaseStartedAt: POMODORO_NOW - 1_410_000,
      completedFocusSessions: 2,
      autoRun: null,
      config: POMODORO_CONFIG,
    },
    expected: {
      version: 4,
      cycleDate: POMODORO_CYCLE_DATE,
      mode: "focus",
      running: true,
      remainingSeconds: 90,
      endsAt: POMODORO_NOW + 90_000,
      phaseId: "focus-1",
      phaseStartedAt: POMODORO_NOW - 1_410_000,
      completedFocusSessions: 2,
      autoRun: null,
      config: POMODORO_CONFIG,
    },
  },
]);

export const FOCUS_NOW = Date.UTC(2026, 7, 15, 3, 0, 0);
export const FOCUS_SESSION_GOLDEN = Object.freeze({
  input: {
    version: 1,
    selectedTodoId: 7,
    activeSession: {
      id: "focus-active",
      automationRunId: "run-1",
      todoId: 7,
      todoTitle: " Golden focus ",
      startedAt: FOCUS_NOW - 60_000,
      plannedSeconds: 60,
    },
    history: [
      {
        id: "focus-old",
        automationRunId: null,
        todoId: 8,
        todoTitle: " Old focus ",
        startedAt: FOCUS_NOW - 180_000,
        completedAt: FOCUS_NOW - 120_000,
        durationSeconds: 60,
      },
      {
        id: "focus-old",
        todoId: 9,
        todoTitle: "duplicate",
        startedAt: FOCUS_NOW - 180_000,
        completedAt: FOCUS_NOW - 120_000,
        durationSeconds: 60,
      },
    ],
  },
  expected: {
    version: 1,
    selectedTodoId: 7,
    activeSession: {
      id: "focus-active",
      automationRunId: "run-1",
      todoId: 7,
      todoTitle: "Golden focus",
      startedAt: FOCUS_NOW - 60_000,
      plannedSeconds: 60,
    },
    history: [
      {
        id: "focus-old",
        automationRunId: null,
        todoId: 8,
        todoTitle: "Old focus",
        startedAt: FOCUS_NOW - 180_000,
        completedAt: FOCUS_NOW - 120_000,
        durationSeconds: 60,
      },
    ],
  },
});

export const DAILY_NOW = Date.parse("2026-08-15T10:00:00+07:00");
export const DAILY_TIMEZONE = "Asia/Ho_Chi_Minh";
export const DAILY_DATE = "2026-08-15";
const DAILY_PLAN = Object.freeze({
  todoId: 7,
  todoTitle: "Golden daily",
  nextAction: "Ship seam",
  targetSessions: 2,
  createdAt: DAILY_NOW - 60_000,
  updatedAt: DAILY_NOW - 60_000,
  mutationId: "plan-golden",
});
const DAILY_PHASE = Object.freeze({
  id: "auto-phase-golden",
  localDate: DAILY_DATE,
  timezone: DAILY_TIMEZONE,
  todoId: 7,
  todoTitle: "Golden daily",
  planRunId: null,
  startedAt: DAILY_NOW - 120_000,
  completedAt: DAILY_NOW - 60_000,
  durationSeconds: 60,
  outcome: "progress",
  note: "done",
  checkedInAt: DAILY_NOW - 30_000,
});

export const DAILY_FOCUS_GOLDEN_CASES = Object.freeze([
  {
    name: "legacy-v1-run-attribution",
    input: {
      version: 1,
      days: [
        {
          localDate: DAILY_DATE,
          timezone: DAILY_TIMEZONE,
          plan: DAILY_PLAN,
          close: null,
        },
      ],
      phaseCredits: [DAILY_PHASE],
    },
    expectedRunId: "legacy-vf1gje",
    expectedBreakId: "legacy-break-zprsjp",
  },
  {
    name: "previous-v3-break-receipt",
    input: {
      version: 3,
      days: [
        {
          localDate: DAILY_DATE,
          timezone: DAILY_TIMEZONE,
          plan: DAILY_PLAN,
          runs: [
            {
              id: "run-golden",
              todoId: 7,
              todoTitle: "Golden daily",
              targetSessions: 2,
              createdAt: DAILY_NOW - 60_000,
              end: null,
            },
          ],
          close: null,
        },
      ],
      phaseCredits: [{ ...DAILY_PHASE, planRunId: "run-golden" }],
    },
    expectedRunId: "run-golden",
    expectedBreakId: "v3-break-j6ahb5",
  },
]);

export function expectedDailyFocusState(expectedRunId, expectedBreakId) {
  return {
    version: 4,
    days: [
      {
        localDate: DAILY_DATE,
        timezone: DAILY_TIMEZONE,
        plan: DAILY_PLAN,
        runs: [
          {
            id: expectedRunId,
            todoId: 7,
            todoTitle: "Golden daily",
            targetSessions: 2,
            createdAt: DAILY_NOW - 60_000,
            end: null,
          },
        ],
        close: null,
      },
    ],
    phaseCredits: [
      {
        ...DAILY_PHASE,
        planRunId: expectedRunId,
        breakCompletedAt: DAILY_NOW - 60_000,
        breakPhaseId: expectedBreakId,
      },
    ],
  };
}
