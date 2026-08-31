import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateUrl = await moduleGraphDataUrl(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
);
const reportSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/daily-focus-report.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./daily-focus-state.js"', JSON.stringify(stateUrl));
const daily = await import(stateUrl);
const reports = await import(dataModule(reportSource));

const TIMEZONE = "Asia/Ho_Chi_Minh";
const REPORT_NOW = Date.parse("2026-08-04T12:00:00+07:00");

function timestamp(localDate, minute = 0) {
  return Date.parse(
    `${localDate}T09:${String(minute).padStart(2, "0")}:00+07:00`,
  );
}

function addDay(
  state,
  {
    localDate,
    todoId,
    targetSessions,
    outcomes,
    closed = false,
  },
) {
  const base = timestamp(localDate);
  let next = daily.setDailyFocusPlan(
    state,
    {
      timezone: TIMEZONE,
      todoId,
      todoTitle: `Todo ${todoId}`,
      nextAction: `Bước ${todoId}`,
      targetSessions,
      mutationId: `plan-${localDate}`,
    },
    base,
  ).state;
  const runId = `run-${localDate}`;
  const allocated = daily.allocateDailyFocusRun(
    next,
    { timezone: TIMEZONE, id: runId },
    base + 1_000,
  );
  assert.equal(allocated.changed, true);
  next = allocated.state;

  outcomes.forEach((outcome, index) => {
    const startedAt = base + 10_000 + index * 120_000;
    const completedAt = startedAt + 60_000;
    const phaseId = `phase-${localDate}-${index}`;
    next = daily.recordDailyFocusCompletion(
      next,
      {
        id: phaseId,
        todoId,
        todoTitle: `Todo ${todoId}`,
        automationRunId: runId,
        startedAt,
        completedAt,
        durationSeconds: 60,
      },
      TIMEZONE,
      completedAt,
    ).state;
    const breakResult = daily.completeDailyFocusRunBreak(
      next,
      {
        planRunId: runId,
        breakPhaseId: `break-${localDate}-${index}`,
        completedAt: completedAt + 500,
      },
      completedAt + 500,
    );
    assert.equal(breakResult.changed, true);
    next = breakResult.state;
    if (outcome !== null) {
      next = daily.checkInDailyFocusCompletion(
        next,
        { phaseId, outcome, note: "" },
        completedAt + 1_000,
      ).state;
    }
  });

  if (closed) {
    const closeAt =
      base + 10_000 + Math.max(outcomes.length, 1) * 120_000 + 1_000;
    next = daily.closeDailyFocusDay(
      next,
      {
        timezone: TIMEZONE,
        id: `close-${localDate}`,
        reflection: `Tổng kết ${localDate}`,
        nextStep: "",
      },
      closeAt,
    ).state;
  }
  return next;
}

function reportState() {
  let state = daily.createDailyFocusState();
  state = addDay(state, {
    localDate: "2026-07-26",
    todoId: 1,
    targetSessions: 1,
    outcomes: [daily.DAILY_FOCUS_OUTCOMES.progress],
  });
  state = addDay(state, {
    localDate: "2026-07-27",
    todoId: 2,
    targetSessions: 2,
    outcomes: [
      daily.DAILY_FOCUS_OUTCOMES.progress,
      daily.DAILY_FOCUS_OUTCOMES.continue,
    ],
    closed: true,
  });
  state = addDay(state, {
    localDate: "2026-07-28",
    todoId: 3,
    targetSessions: 2,
    outcomes: [daily.DAILY_FOCUS_OUTCOMES.blocked],
  });
  state = addDay(state, {
    localDate: "2026-08-02",
    todoId: 4,
    targetSessions: 1,
    outcomes: [daily.DAILY_FOCUS_OUTCOMES.completionRequested],
    closed: true,
  });
  state = addDay(state, {
    localDate: "2026-08-03",
    todoId: 5,
    targetSessions: 1,
    outcomes: [daily.DAILY_FOCUS_OUTCOMES.progress],
  });
  return state;
}

test("calendar week uses Monday-inclusive and next-Monday-exclusive bounds", () => {
  assert.deepEqual(
    reports.dailyFocusPeriodBounds("week", "2026-07-30"),
    {
      period: "week",
      startDate: "2026-07-27",
      endDateExclusive: "2026-08-03",
    },
  );
  assert.deepEqual(
    reports.dailyFocusPeriodBounds("week", "2026-01-01"),
    {
      period: "week",
      startDate: "2025-12-29",
      endDateExclusive: "2026-01-05",
    },
  );
});

test("month bounds handle leap years and reject invalid inputs", () => {
  assert.deepEqual(
    reports.dailyFocusPeriodBounds("month", "2028-02-29"),
    {
      period: "month",
      startDate: "2028-02-01",
      endDateExclusive: "2028-03-01",
    },
  );
  assert.equal(
    reports.dailyFocusPeriodBounds("month", "2026-02-30"),
    null,
  );
  assert.equal(
    reports.dailyFocusPeriodBounds("quarter", "2026-07-28"),
    null,
  );
});

test("weekly report excludes both adjacent boundary days and aggregates outcomes", () => {
  const state = reportState();
  const before = JSON.stringify(state);
  const report = reports.aggregateDailyFocusReport(state, {
    period: "week",
    anchorDate: "2026-07-30",
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });

  assert.equal(report.startDate, "2026-07-27");
  assert.equal(report.endDateExclusive, "2026-08-03");
  assert.equal(report.plannedDays, 3);
  assert.equal(report.activeDays, 3);
  assert.equal(report.closedDays, 2);
  assert.equal(report.goalMetDays, 2);
  assert.equal(report.targetSessions, 5);
  assert.equal(report.sessions, 4);
  assert.equal(report.durationSeconds, 240);
  assert.equal(report.checkedIn, 4);
  assert.equal(report.pendingCheckIns, 0);
  assert.equal(report.outcomes.progress, 1);
  assert.equal(report.outcomes.continue, 1);
  assert.equal(report.outcomes.blocked, 1);
  assert.equal(report.outcomes.completion_requested, 1);
  assert.deepEqual(
    report.breakdown.map((day) => day.localDate),
    ["2026-08-02", "2026-07-28", "2026-07-27"],
  );
  assert.equal(JSON.stringify(state), before);
});

test("monthly report uses the calendar month rather than a rolling window", () => {
  const report = reports.aggregateDailyFocusReport(reportState(), {
    period: "month",
    anchorDate: "2026-07-01",
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });

  assert.equal(report.startDate, "2026-07-01");
  assert.equal(report.endDateExclusive, "2026-08-01");
  assert.equal(report.plannedDays, 3);
  assert.equal(report.sessions, 4);
  assert.equal(report.durationSeconds, 240);
  assert.equal(report.closedDays, 1);
  assert.deepEqual(
    report.breakdown.map((day) => day.localDate),
    ["2026-07-28", "2026-07-27", "2026-07-26"],
  );
});

test("a plan-only day is planned but not active", () => {
  const state = addDay(daily.createDailyFocusState(), {
    localDate: "2026-07-28",
    todoId: 7,
    targetSessions: 1,
    outcomes: [],
  });
  const report = reports.aggregateDailyFocusReport(state, {
    period: "week",
    anchorDate: "2026-07-28",
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });

  assert.equal(report.plannedDays, 1);
  assert.equal(report.activeDays, 0);
  assert.equal(report.sessions, 0);
  assert.equal(report.goalMetDays, 0);
  assert.equal(report.breakdown.length, 1);
  assert.equal(report.breakdown[0].sessions, 0);
  assert.equal(report.breakdown[0].metTarget, false);
});

test("free and mismatched focus count as activity but not planned progress", () => {
  const base = timestamp("2026-07-28");
  let state = daily.setDailyFocusPlan(
    daily.createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Todo 7",
      nextAction: "Bước 7",
      targetSessions: 2,
      mutationId: "plan-mismatch-report",
    },
    base,
  ).state;
  const runId = "run-mismatch-report";
  state = daily.allocateDailyFocusRun(
    state,
    { timezone: TIMEZONE, id: runId },
    base + 1_000,
  ).state;
  for (const [id, todoId, automationRunId] of [
    ["phase-mismatched-report", 8, runId],
    ["phase-free-report", 7, null],
  ]) {
    const startedAt =
      base + 10_000 + state.phaseCredits.length * 120_000;
    const completedAt = startedAt + 60_000;
    state = daily.recordDailyFocusCompletion(
      state,
      {
        id,
        todoId,
        todoTitle: todoId === 7 ? "Todo 7" : "Todo khác",
        ...(automationRunId === null ? {} : { automationRunId }),
        startedAt,
        completedAt,
        durationSeconds: 60,
      },
      TIMEZONE,
      completedAt,
    ).state;
  }
  const report = reports.aggregateDailyFocusReport(state, {
    period: "week",
    anchorDate: "2026-07-28",
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });

  assert.equal(report.activeDays, 1);
  assert.equal(report.sessions, 2);
  assert.equal(report.goalMetDays, 0);
  assert.equal(report.breakdown[0].plannedSessions, 0);
  assert.equal(report.breakdown[0].metTarget, false);
});

test("report totals append-only runs while keeping manual focus separate", () => {
  const localDate = "2026-07-29";
  const base = timestamp(localDate);
  let state = daily.setDailyFocusPlan(
    daily.createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Todo 7",
      nextAction: "Bước 7",
      targetSessions: 2,
      mutationId: "plan-report-run-1",
    },
    base,
  ).state;
  state = daily.allocateDailyFocusRun(
    state,
    { timezone: TIMEZONE, id: "report-run-1" },
    base + 1_000,
  ).state;
  for (let index = 0; index < 2; index += 1) {
    const startedAt = base + 10_000 + index * 120_000;
    const completedAt = startedAt + 60_000;
    state = daily.recordDailyFocusCompletion(
      state,
      {
        id: `report-run-1-phase-${index}`,
        todoId: 7,
        todoTitle: "Todo 7",
        automationRunId: "report-run-1",
        startedAt,
        completedAt,
        durationSeconds: 60,
      },
      TIMEZONE,
      completedAt,
    ).state;
    const breakResult = daily.completeDailyFocusRunBreak(
      state,
      {
        planRunId: "report-run-1",
        breakPhaseId: `report-run-1-break-${index}`,
        completedAt: completedAt + 1_000,
      },
      completedAt + 1_000,
    );
    assert.equal(breakResult.changed, true);
    state = breakResult.state;
  }

  const secondPlanAt = base + 260_000;
  state = daily.setDailyFocusPlan(
    state,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Todo 8",
      nextAction: "Bước 8",
      targetSessions: 1,
      mutationId: "plan-report-run-2",
    },
    secondPlanAt,
  ).state;
  state = daily.allocateDailyFocusRun(
    state,
    { timezone: TIMEZONE, id: "report-run-2" },
    secondPlanAt + 1_000,
  ).state;
  const plannedStartedAt = base + 270_000;
  const plannedCompletedAt = plannedStartedAt + 60_000;
  state = daily.recordDailyFocusCompletion(
    state,
    {
      id: "report-run-2-phase",
      todoId: 8,
      todoTitle: "Todo 8",
      automationRunId: "report-run-2",
      startedAt: plannedStartedAt,
      completedAt: plannedCompletedAt,
      durationSeconds: 60,
    },
    TIMEZONE,
    plannedCompletedAt,
  ).state;
  const finalBreakAt = plannedCompletedAt + 1_000;
  const finalBreak = daily.completeDailyFocusRunBreak(
    state,
    {
      planRunId: "report-run-2",
      breakPhaseId: "report-run-2-break",
      completedAt: finalBreakAt,
    },
    finalBreakAt,
  );
  assert.equal(finalBreak.changed, true);
  state = finalBreak.state;
  const manualStartedAt = base + 390_000;
  const manualCompletedAt = manualStartedAt + 60_000;
  state = daily.recordDailyFocusCompletion(
    state,
    {
      id: "report-manual-same-todo",
      todoId: 8,
      todoTitle: "Todo 8",
      startedAt: manualStartedAt,
      completedAt: manualCompletedAt,
      durationSeconds: 60,
    },
    TIMEZONE,
    manualCompletedAt,
  ).state;

  const report = reports.aggregateDailyFocusReport(state, {
    period: "week",
    anchorDate: localDate,
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });
  assert.equal(report.sessions, 4);
  assert.equal(report.targetSessions, 3);
  assert.equal(report.goalMetDays, 1);
  assert.equal(report.breakdown[0].plannedSessions, 3);
  assert.equal(report.breakdown[0].targetSessions, 3);
  assert.equal(report.breakdown[0].metTarget, true);
});

test("report keeps completed history but removes abandoned sessions from effective target", () => {
  const localDate = "2026-07-30";
  const base = timestamp(localDate);
  let state = addDay(daily.createDailyFocusState(), {
    localDate,
    todoId: 9,
    targetSessions: 3,
    outcomes: [daily.DAILY_FOCUS_OUTCOMES.progress],
  });
  const endedAt = base + 300_000;
  const ended = daily.endIncompleteDailyFocusRun(
    state,
    {
      timezone: TIMEZONE,
      runId: `run-${localDate}`,
      id: "report-ended-run",
      activeFocus: false,
    },
    endedAt,
  );
  assert.equal(ended.changed, true);
  state = ended.state;

  const report = reports.aggregateDailyFocusReport(state, {
    period: "week",
    anchorDate: localDate,
    timezone: TIMEZONE,
    now: REPORT_NOW,
  });
  assert.equal(report.sessions, 1);
  assert.equal(report.targetSessions, 1);
  assert.equal(report.endedRuns, 1);
  assert.equal(report.abandonedSessions, 2);
  assert.equal(report.breakdown[0].plannedSessions, 1);
  assert.equal(report.breakdown[0].targetSessions, 1);
  assert.equal(report.breakdown[0].endedRuns, 1);
  assert.equal(report.breakdown[0].abandonedSessions, 2);
});
