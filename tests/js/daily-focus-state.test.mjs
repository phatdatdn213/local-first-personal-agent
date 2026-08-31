import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const daily = await importModuleGraph(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
);

const {
  DAILY_FOCUS_OUTCOMES,
  DAILY_FOCUS_RETENTION_DAYS,
  DAILY_FOCUS_STATE_VERSION,
  allocateDailyFocusRun,
  checkInDailyFocusCompletion,
  closeDailyFocusDay,
  completeDailyFocusRunBreak,
  createDailyFocusState,
  endIncompleteDailyFocusRun,
  findDailyFocusDay,
  findIncompleteDailyFocusRun,
  localDateForTimestamp,
  mergeDailyFocusStates,
  normalizeDailyFocusState,
  recordDailyFocusCompletion,
  setDailyFocusPlan,
  summarizeDailyFocusDay,
  updateDailyFocusNextAction,
} = daily;

const TIMEZONE = "Asia/Ho_Chi_Minh";
const NOW = Date.parse("2026-07-28T09:00:00+07:00");
const COMPLETED_AT = NOW + 60_000;

function focusRecord(
  id = "phase-1",
  completedAt = COMPLETED_AT,
  {
    todoId = 7,
    todoTitle = "Chuẩn bị báo cáo",
    automationRunId,
  } = {},
) {
  return {
    id,
    todoId,
    todoTitle,
    ...(automationRunId === undefined ? {} : { automationRunId }),
    startedAt: completedAt - 60_000,
    completedAt,
    durationSeconds: 60,
  };
}

function plannedState(now = NOW) {
  return setDailyFocusPlan(
    createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: "7",
      todoTitle: "Chuẩn bị báo cáo",
      nextAction: "Viết phần kết luận",
      targetSessions: "2",
      mutationId: "plan-1",
    },
    now,
  );
}

function completeRunBreak(
  state,
  planRunId,
  breakPhaseId,
  completedAt,
) {
  return completeDailyFocusRunBreak(
    state,
    { planRunId, breakPhaseId, completedAt },
    completedAt,
  );
}

test("plan, natural completion, check-in, and close form one local daily loop", () => {
  const planned = plannedState();
  assert.equal(planned.changed, true);
  assert.equal(planned.reason, "saved");
  assert.equal(
    localDateForTimestamp(NOW, TIMEZONE),
    "2026-07-28",
  );
  const allocated = allocateDailyFocusRun(
    planned.state,
    { timezone: TIMEZONE, id: "run-local-loop" },
    NOW,
  );
  assert.equal(allocated.changed, true);

  const credited = recordDailyFocusCompletion(
    allocated.state,
    focusRecord("phase-1", COMPLETED_AT, {
      automationRunId: "run-local-loop",
    }),
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(credited.changed, true);
  assert.equal(credited.reason, "credited");
  const breakCompleted = completeRunBreak(
    credited.state,
    "run-local-loop",
    "break-local-loop-1",
    COMPLETED_AT + 500,
  );
  assert.equal(breakCompleted.changed, true);

  const checkedIn = checkInDailyFocusCompletion(
    breakCompleted.state,
    {
      phaseId: "phase-1",
      outcome: DAILY_FOCUS_OUTCOMES.progress,
      note: "Đã có bản nháp.",
    },
    COMPLETED_AT + 1_000,
  );
  assert.equal(checkedIn.changed, true);
  assert.equal(checkedIn.reason, "checked_in");

  const closed = closeDailyFocusDay(
    checkedIn.state,
    {
      timezone: TIMEZONE,
      id: "close-1",
      reflection: "Đã hoàn thành phần quan trọng nhất.",
      nextStep: "Rà soát số liệu.",
    },
    COMPLETED_AT + 2_000,
  );
  assert.equal(closed.changed, true);
  assert.equal(closed.reason, "closed");

  const summary = summarizeDailyFocusDay(
    closed.state,
    "2026-07-28",
    TIMEZONE,
    COMPLETED_AT + 2_000,
  );
  assert.equal(summary.sessions, 1);
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.durationSeconds, 60);
  assert.equal(summary.checkedIn, 1);
  assert.equal(summary.pendingCheckIns, 0);
  assert.equal(summary.metTarget, false);
  assert.equal(summary.close.reflection, "Đã hoàn thành phần quan trọng nhất.");
});

test("a daily plan accepts up to four focus sessions", () => {
  const fourSessions = setDailyFocusPlan(
    createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      nextAction: "Viết phần kết luận",
      targetSessions: "4",
      mutationId: "plan-four-sessions",
    },
    NOW,
  );
  assert.equal(fourSessions.changed, true);
  assert.equal(fourSessions.state.days[0].plan.targetSessions, 4);

  const fiveSessions = setDailyFocusPlan(
    createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      nextAction: "Viết phần kết luận",
      targetSessions: "5",
      mutationId: "plan-five-sessions",
    },
    NOW,
  );
  assert.equal(fiveSessions.changed, false);
  assert.equal(fiveSessions.reason, "invalid_plan");
});

test("editing the next action keeps the active run budget and progress", () => {
  const allocatedAt = NOW + 1_000;
  const allocated = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-goal-edit" },
    allocatedAt,
  );
  assert.equal(allocated.changed, true);

  const completedAt = allocatedAt + 60_000;
  const credited = recordDailyFocusCompletion(
    allocated.state,
    focusRecord("phase-goal-edit", completedAt, {
      automationRunId: "run-goal-edit",
    }),
    TIMEZONE,
    completedAt,
  );
  const updatedAt = completedAt + 1_000;
  const updated = updateDailyFocusNextAction(
    credited.state,
    {
      timezone: TIMEZONE,
      nextAction: "Rà soát lại phần kết luận",
      mutationId: "goal-edit-2",
    },
    updatedAt,
  );

  assert.equal(updated.changed, true);
  let summary = summarizeDailyFocusDay(
    updated.state,
    "2026-07-28",
    TIMEZONE,
    updatedAt,
  );
  assert.equal(summary.plan.nextAction, "Rà soát lại phần kết luận");
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.plannedSessions, 0);
  assert.equal(summary.currentRun.id, "run-goal-edit");
  assert.equal(summary.currentRun.remainingSessions, 2);
  assert.deepEqual(
    summary.runs.map(({ id, targetSessions }) => ({ id, targetSessions })),
    [{ id: "run-goal-edit", targetSessions: 2 }],
  );

  const breakCompletedAt = updatedAt + 1_000;
  const breakCompleted = completeRunBreak(
    updated.state,
    "run-goal-edit",
    "break-goal-edit-1",
    breakCompletedAt,
  );
  assert.equal(breakCompleted.changed, true);
  summary = summarizeDailyFocusDay(
    breakCompleted.state,
    "2026-07-28",
    TIMEZONE,
    breakCompletedAt,
  );
  assert.equal(summary.plan.nextAction, "Rà soát lại phần kết luận");
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.currentRun.remainingSessions, 1);
});

test("completed runs append cumulatively for the same Todo", () => {
  const firstAllocatedAt = NOW + 1_000;
  let result = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-same-1" },
    firstAllocatedAt,
  );
  assert.equal(result.changed, true);
  let state = result.state;

  for (let index = 0; index < 2; index += 1) {
    const completedAt = NOW + 61_000 + index * 61_000;
    const credited = recordDailyFocusCompletion(
      state,
      focusRecord(`phase-same-1-${index}`, completedAt, {
        automationRunId: "run-same-1",
      }),
      TIMEZONE,
      completedAt,
    );
    const breakCompleted = completeRunBreak(
      credited.state,
      "run-same-1",
      `break-same-1-${index}`,
      completedAt + 1_000,
    );
    assert.equal(breakCompleted.changed, true);
    state = breakCompleted.state;
  }

  const secondPlanAt = NOW + 184_000;
  result = setDailyFocusPlan(
    state,
    {
      timezone: TIMEZONE,
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      nextAction: "Biên tập bản hoàn chỉnh",
      targetSessions: 3,
      mutationId: "plan-same-2",
    },
    secondPlanAt,
  );
  assert.equal(result.changed, true);
  result = allocateDailyFocusRun(
    result.state,
    { timezone: TIMEZONE, id: "run-same-2" },
    secondPlanAt + 1_000,
  );
  assert.equal(result.changed, true);
  state = result.state;

  let summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    secondPlanAt + 1_000,
  );
  assert.equal(summary.plannedSessions, 2);
  assert.equal(summary.targetSessions, 5);
  assert.equal(summary.metTarget, false);
  assert.equal(summary.currentRun.id, "run-same-2");
  assert.equal(summary.currentRun.remainingSessions, 3);

  for (let index = 0; index < 3; index += 1) {
    const completedAt = NOW + 245_000 + index * 61_000;
    const credited = recordDailyFocusCompletion(
      state,
      focusRecord(`phase-same-2-${index}`, completedAt, {
        automationRunId: "run-same-2",
      }),
      TIMEZONE,
      completedAt,
    );
    const breakCompleted = completeRunBreak(
      credited.state,
      "run-same-2",
      `break-same-2-${index}`,
      completedAt + 1_000,
    );
    assert.equal(breakCompleted.changed, true);
    state = breakCompleted.state;
  }
  summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    NOW + 368_000,
  );
  assert.equal(summary.plannedSessions, 5);
  assert.equal(summary.targetSessions, 5);
  assert.equal(summary.metTarget, true);
  assert.equal(summary.currentRun, null);
});

test("a later run may switch Todo without losing cumulative progress", () => {
  let result = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-todo-7" },
    NOW + 1_000,
  );
  let state = result.state;
  for (let index = 0; index < 2; index += 1) {
    const completedAt = NOW + 61_000 + index * 61_000;
    const credited = recordDailyFocusCompletion(
      state,
      focusRecord(`phase-todo-7-${index}`, completedAt, {
        automationRunId: "run-todo-7",
      }),
      TIMEZONE,
      completedAt,
    );
    state = completeRunBreak(
      credited.state,
      "run-todo-7",
      `break-todo-7-${index}`,
      completedAt + 1_000,
    ).state;
  }

  const nextPlanAt = NOW + 184_000;
  result = setDailyFocusPlan(
    state,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Chuẩn bị slide",
      nextAction: "Tạo slide tóm tắt",
      targetSessions: 1,
      mutationId: "plan-todo-8",
    },
    nextPlanAt,
  );
  assert.equal(result.changed, true);
  result = allocateDailyFocusRun(
    result.state,
    { timezone: TIMEZONE, id: "run-todo-8" },
    nextPlanAt + 1_000,
  );
  state = result.state;

  let summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    nextPlanAt + 1_000,
  );
  assert.equal(summary.plan.todoId, 8);
  assert.equal(summary.plannedSessions, 2);
  assert.equal(summary.targetSessions, 3);
  assert.equal(summary.currentRun.todoId, 8);

  const finalAt = NOW + 245_000;
  const finalCredit = recordDailyFocusCompletion(
    state,
    focusRecord("phase-todo-8", finalAt, {
      todoId: 8,
      todoTitle: "Chuẩn bị slide",
      automationRunId: "run-todo-8",
    }),
    TIMEZONE,
    finalAt,
  );
  const finalBreakAt = finalAt + 1_000;
  state = completeRunBreak(
    finalCredit.state,
    "run-todo-8",
    "break-todo-8",
    finalBreakAt,
  ).state;
  summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    finalBreakAt,
  );
  assert.equal(summary.plannedSessions, 3);
  assert.equal(summary.targetSessions, 3);
  assert.equal(summary.metTarget, true);
});

test("manual focus on the planned Todo is activity but never run progress", () => {
  const allocated = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-provenance" },
    NOW + 1_000,
  );
  const manualAt = NOW + 61_000;
  let state = recordDailyFocusCompletion(
    allocated.state,
    focusRecord("phase-manual-same-todo", manualAt),
    TIMEZONE,
    manualAt,
  ).state;
  let summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    manualAt,
  );
  assert.equal(summary.sessions, 1);
  assert.equal(summary.plannedSessions, 0);
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.currentRun.remainingSessions, 2);

  const automatedAt = NOW + 122_000;
  state = recordDailyFocusCompletion(
    state,
    focusRecord("phase-automated-same-todo", automatedAt, {
      automationRunId: "run-provenance",
    }),
    TIMEZONE,
    automatedAt,
  ).state;
  summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    automatedAt,
  );
  assert.equal(summary.sessions, 2);
  assert.equal(summary.plannedSessions, 0);
  assert.equal(summary.currentRun.remainingSessions, 2);

  const automatedBreakAt = automatedAt + 1_000;
  state = completeRunBreak(
    state,
    "run-provenance",
    "break-provenance-1",
    automatedBreakAt,
  ).state;
  summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    automatedBreakAt,
  );
  assert.equal(summary.sessions, 2);
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.currentRun.remainingSessions, 1);
});

test("an incomplete stopped run is resumed instead of allocating another run", () => {
  const first = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-stopped" },
    NOW + 1_000,
  );
  const completedAt = NOW + 61_000;
  const state = recordDailyFocusCompletion(
    first.state,
    focusRecord("phase-before-stop", completedAt, {
      automationRunId: "run-stopped",
    }),
    TIMEZONE,
    completedAt,
  ).state;

  const incomplete = findIncompleteDailyFocusRun(
    state,
    "2026-07-28",
    TIMEZONE,
    completedAt,
  );
  assert.equal(incomplete.id, "run-stopped");
  assert.equal(incomplete.completedSessions, 0);
  assert.equal(incomplete.remainingSessions, 2);
  const afterCancel = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    completedAt + 1_000,
  );
  assert.equal(afterCancel.plannedSessions, 0);
  assert.equal(afterCancel.currentRun.remainingSessions, 2);

  const attempted = allocateDailyFocusRun(
    state,
    { timezone: TIMEZONE, id: "run-must-not-exist" },
    completedAt + 1_000,
  );
  assert.equal(attempted.changed, false);
  assert.equal(attempted.reason, "run_incomplete");
  assert.equal(attempted.run.id, "run-stopped");
  assert.equal(attempted.state.days[0].runs.length, 1);
});

test("ending an incomplete run keeps completed cycles and unlocks a new plan", () => {
  let state = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-ended-by-user" },
    NOW + 1_000,
  ).state;
  const focusCompletedAt = NOW + 61_000;
  state = recordDailyFocusCompletion(
    state,
    focusRecord("phase-before-run-end", focusCompletedAt, {
      automationRunId: "run-ended-by-user",
    }),
    TIMEZONE,
    focusCompletedAt,
  ).state;
  const breakCompletedAt = focusCompletedAt + 1_000;
  state = completeRunBreak(
    state,
    "run-ended-by-user",
    "break-before-run-end",
    breakCompletedAt,
  ).state;

  const endedAt = breakCompletedAt + 1_000;
  const ended = endIncompleteDailyFocusRun(
    state,
    {
      timezone: TIMEZONE,
      runId: "run-ended-by-user",
      id: "end-run-by-user",
      activeFocus: false,
    },
    endedAt,
  );
  assert.equal(ended.changed, true);
  assert.equal(ended.reason, "run_ended");
  assert.equal(ended.state.phaseCredits.length, 1);

  let summary = summarizeDailyFocusDay(
    ended.state,
    "2026-07-28",
    TIMEZONE,
    endedAt,
  );
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 1);
  assert.equal(summary.currentRun, null);
  assert.equal(summary.endedRuns, 1);
  assert.equal(summary.abandonedSessions, 1);
  assert.deepEqual(summary.runs[0].end, {
    id: "end-run-by-user",
    endedAt,
  });

  const replannedAt = endedAt + 1_000;
  const replanned = setDailyFocusPlan(
    ended.state,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Chuẩn bị slide",
      nextAction: "Tạo slide đầu tiên",
      targetSessions: 2,
      mutationId: "plan-after-ended-run",
    },
    replannedAt,
  );
  assert.equal(replanned.changed, true);
  const allocated = allocateDailyFocusRun(
    replanned.state,
    { timezone: TIMEZONE, id: "run-after-ended-run" },
    replannedAt + 1_000,
  );
  assert.equal(allocated.changed, true);
  summary = summarizeDailyFocusDay(
    allocated.state,
    "2026-07-28",
    TIMEZONE,
    replannedAt + 1_000,
  );
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 3);
  assert.equal(summary.currentRun.todoId, 8);
  assert.equal(summary.currentRun.remainingSessions, 2);
});

test("run-end receipt survives stale-tab merge and refuses active focus", () => {
  const base = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-end-merge" },
    NOW + 1_000,
  ).state;
  const blocked = endIncompleteDailyFocusRun(
    base,
    {
      timezone: TIMEZONE,
      runId: "run-end-merge",
      id: "end-while-active",
      activeFocus: true,
    },
    NOW + 2_000,
  );
  assert.equal(blocked.changed, false);
  assert.equal(blocked.reason, "focus_active");

  const endedAt = NOW + 3_000;
  const ended = endIncompleteDailyFocusRun(
    base,
    {
      timezone: TIMEZONE,
      runId: "run-end-merge",
      id: "end-merge-receipt",
      activeFocus: false,
    },
    endedAt,
  ).state;
  const leftRight = mergeDailyFocusStates(base, ended, endedAt);
  const rightLeft = mergeDailyFocusStates(ended, base, endedAt);
  assert.deepEqual(leftRight, rightLeft);
  assert.equal(leftRight.days[0].runs[0].end.id, "end-merge-receipt");
  assert.equal(
    findIncompleteDailyFocusRun(
      leftRight,
      "2026-07-28",
      TIMEZONE,
      endedAt,
    ),
    null,
  );
});

test("a completed break advances one session and its phase ID is idempotent", () => {
  const allocated = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-break-idempotent" },
    NOW + 1_000,
  );
  const canceledFocusAt = NOW + 61_000;
  let state = recordDailyFocusCompletion(
    allocated.state,
    focusRecord("phase-canceled-during-break", canceledFocusAt, {
      automationRunId: "run-break-idempotent",
    }),
    TIMEZONE,
    canceledFocusAt,
  ).state;
  let summary = summarizeDailyFocusDay(
    state,
    "2026-07-28",
    TIMEZONE,
    canceledFocusAt + 1_000,
  );
  assert.equal(summary.sessions, 1);
  assert.equal(summary.plannedSessions, 0);

  const resumedFocusAt = NOW + 122_000;
  state = recordDailyFocusCompletion(
    state,
    focusRecord("phase-after-resume", resumedFocusAt, {
      automationRunId: "run-break-idempotent",
    }),
    TIMEZONE,
    resumedFocusAt,
  ).state;
  const breakCompletedAt = resumedFocusAt + 1_000;
  const completed = completeRunBreak(
    state,
    "run-break-idempotent",
    "break-after-resume",
    breakCompletedAt,
  );
  assert.equal(completed.changed, true);
  summary = summarizeDailyFocusDay(
    completed.state,
    "2026-07-28",
    TIMEZONE,
    breakCompletedAt,
  );
  assert.equal(summary.sessions, 2);
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.currentRun.remainingSessions, 1);
  const canceledCredit = completed.state.phaseCredits.find(
    (credit) => credit.id === "phase-canceled-during-break",
  );
  const resumedCredit = completed.state.phaseCredits.find(
    (credit) => credit.id === "phase-after-resume",
  );
  assert.equal(canceledCredit.breakCompletedAt, null);
  assert.equal(resumedCredit.breakPhaseId, "break-after-resume");

  const duplicate = completeRunBreak(
    completed.state,
    "run-break-idempotent",
    "break-after-resume",
    breakCompletedAt,
  );
  assert.equal(duplicate.changed, false);
  assert.deepEqual(duplicate.state, completed.state);
  summary = summarizeDailyFocusDay(
    duplicate.state,
    "2026-07-28",
    TIMEZONE,
    breakCompletedAt,
  );
  assert.equal(summary.plannedSessions, 1);
});

test("run allocation and its credits merge idempotently and commutatively", () => {
  const base = plannedState().state;
  const runBranch = allocateDailyFocusRun(
    base,
    { timezone: TIMEZONE, id: "run-merge" },
    NOW + 1_000,
  ).state;
  const completedAt = NOW + 61_000;
  const creditedBranch = recordDailyFocusCompletion(
    runBranch,
    focusRecord("phase-run-merge", completedAt, {
      automationRunId: "run-merge",
    }),
    TIMEZONE,
    completedAt,
  ).state;
  const breakCompletedAt = completedAt + 1_000;
  const creditBranch = completeRunBreak(
    creditedBranch,
    "run-merge",
    "break-run-merge",
    breakCompletedAt,
  ).state;

  const leftRight = mergeDailyFocusStates(
    runBranch,
    creditBranch,
    breakCompletedAt,
  );
  const rightLeft = mergeDailyFocusStates(
    creditBranch,
    runBranch,
    breakCompletedAt,
  );
  assert.deepEqual(leftRight, rightLeft);
  assert.deepEqual(
    mergeDailyFocusStates(leftRight, leftRight, breakCompletedAt),
    leftRight,
  );
  assert.equal(leftRight.days[0].runs.length, 1);
  assert.equal(leftRight.phaseCredits.length, 1);
  const summary = summarizeDailyFocusDay(
    leftRight,
    "2026-07-28",
    TIMEZONE,
    breakCompletedAt,
  );
  assert.equal(summary.plannedSessions, 1);
  assert.equal(summary.targetSessions, 2);
});

test("concurrent tabs keep one deterministic incomplete run", () => {
  const base = plannedState().state;
  const left = allocateDailyFocusRun(
    base,
    { timezone: TIMEZONE, id: "concurrent-run-a" },
    NOW + 1_000,
  ).state;
  const right = allocateDailyFocusRun(
    base,
    { timezone: TIMEZONE, id: "concurrent-run-b" },
    NOW + 1_000,
  ).state;
  const leftRight = mergeDailyFocusStates(left, right, NOW + 2_000);
  const rightLeft = mergeDailyFocusStates(right, left, NOW + 2_000);
  assert.deepEqual(leftRight, rightLeft);

  const summary = summarizeDailyFocusDay(
    leftRight,
    "2026-07-28",
    TIMEZONE,
    NOW + 2_000,
  );
  assert.equal(summary.runs.length, 2);
  assert.equal(summary.currentRun.id, "concurrent-run-a");
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.endedRuns, 1);
  assert.equal(summary.abandonedSessions, 2);
  assert.match(
    summary.runs.find((run) => run.id === "concurrent-run-b").end.id,
    /^concurrent-end-/u,
  );

  const syncedLoserFocusAt = NOW + 31_000;
  const syncedLoser = recordDailyFocusCompletion(
    leftRight,
    focusRecord("focus-after-conflict-sync", syncedLoserFocusAt, {
      automationRunId: "concurrent-run-b",
    }),
    TIMEZONE,
    syncedLoserFocusAt,
  ).state;
  const syncedBreak = completeRunBreak(
    syncedLoser,
    "concurrent-run-b",
    "break-after-conflict-sync",
    syncedLoserFocusAt + 1_000,
  );
  assert.equal(syncedBreak.changed, true);
  assert.equal(
    summarizeDailyFocusDay(
      syncedBreak.state,
      "2026-07-28",
      TIMEZONE,
      syncedLoserFocusAt + 1_000,
    ).plannedSessions,
    1,
  );

  const loserFocusAt = NOW + 61_000;
  let completedLoser = recordDailyFocusCompletion(
    right,
    focusRecord("focus-from-concurrent-loser", loserFocusAt, {
      automationRunId: "concurrent-run-b",
    }),
    TIMEZONE,
    loserFocusAt,
  ).state;
  completedLoser = completeRunBreak(
    completedLoser,
    "concurrent-run-b",
    "break-from-concurrent-loser",
    loserFocusAt + 1_000,
  ).state;
  const mergedLateCompletion = mergeDailyFocusStates(
    leftRight,
    completedLoser,
    loserFocusAt + 1_000,
  );
  const afterLateCompletion = summarizeDailyFocusDay(
    mergedLateCompletion,
    "2026-07-28",
    TIMEZONE,
    loserFocusAt + 1_000,
  );
  const endedLoser = afterLateCompletion.runs.find(
    (run) => run.id === "concurrent-run-b",
  );
  assert.equal(afterLateCompletion.plannedSessions, 1);
  assert.equal(afterLateCompletion.targetSessions, 3);
  assert.equal(afterLateCompletion.currentRun.id, "concurrent-run-a");
  assert.equal(endedLoser.completedSessions, 1);
  assert.equal(endedLoser.abandonedSessions, 1);
  assert.equal(endedLoser.end.endedAt, loserFocusAt + 1_000);
});

test("duplicate phases and duplicate check-ins are idempotent", () => {
  const first = recordDailyFocusCompletion(
    plannedState().state,
    focusRecord(),
    TIMEZONE,
    COMPLETED_AT,
  );
  const duplicate = recordDailyFocusCompletion(
    first.state,
    focusRecord(),
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(duplicate.changed, false);
  assert.equal(duplicate.reason, "duplicate_phase");
  assert.equal(duplicate.state.phaseCredits.length, 1);

  const checkedIn = checkInDailyFocusCompletion(
    duplicate.state,
    {
      phaseId: "phase-1",
      outcome: DAILY_FOCUS_OUTCOMES.continue,
      note: "",
    },
    COMPLETED_AT + 1_000,
  );
  const secondCheckIn = checkInDailyFocusCompletion(
    checkedIn.state,
    {
      phaseId: "phase-1",
      outcome: DAILY_FOCUS_OUTCOMES.completionRequested,
      note: "Không được ghi đè.",
    },
    COMPLETED_AT + 2_000,
  );
  assert.equal(secondCheckIn.changed, false);
  assert.equal(secondCheckIn.reason, "already_checked_in");
  assert.equal(
    secondCheckIn.state.phaseCredits[0].outcome,
    DAILY_FOCUS_OUTCOMES.continue,
  );
});

test("a natural focus completion is credited even without a daily plan", () => {
  const credited = recordDailyFocusCompletion(
    createDailyFocusState(),
    focusRecord("phase-without-plan"),
    TIMEZONE,
    COMPLETED_AT,
  );

  assert.equal(credited.changed, true);
  assert.equal(credited.reason, "credited");
  assert.equal(credited.state.days.length, 0);
  assert.equal(credited.state.phaseCredits.length, 1);
  const summary = summarizeDailyFocusDay(
    credited.state,
    "2026-07-28",
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(summary.plan, null);
  assert.equal(summary.sessions, 1);
  assert.equal(summary.pendingCheckIns, 1);
});

test("mismatched and free focus sessions do not meet the planned Todo target", () => {
  const allocated = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-mismatch" },
    NOW,
  );
  const mismatched = recordDailyFocusCompletion(
    allocated.state,
    {
      ...focusRecord("phase-mismatched", COMPLETED_AT, {
        todoId: 8,
        todoTitle: "Todo khác",
        automationRunId: "run-mismatch",
      }),
    },
    TIMEZONE,
    COMPLETED_AT,
  );
  const freeCompletedAt = COMPLETED_AT + 120_000;
  const free = recordDailyFocusCompletion(
    mismatched.state,
    {
      ...focusRecord("phase-free", freeCompletedAt),
      todoId: null,
      todoTitle: null,
    },
    TIMEZONE,
    freeCompletedAt,
  );
  const summary = summarizeDailyFocusDay(
    free.state,
    "2026-07-28",
    TIMEZONE,
    freeCompletedAt,
  );

  assert.equal(summary.sessions, 2);
  assert.equal(summary.plannedSessions, 0);
  assert.equal(summary.targetSessions, 2);
  assert.equal(summary.currentRun.remainingSessions, 2);
  assert.equal(summary.metTarget, false);
});

test("close rejects an active focus and a known pending check-in", () => {
  const activeClose = closeDailyFocusDay(
    plannedState().state,
    {
      timezone: TIMEZONE,
      id: "close-active",
      reflection: "Không được đóng.",
      nextStep: "",
      activeFocus: true,
    },
    NOW + 1_000,
  );
  assert.equal(activeClose.changed, false);
  assert.equal(activeClose.reason, "focus_active");
  assert.equal(activeClose.state.days[0].close, null);

  const pending = recordDailyFocusCompletion(
    plannedState().state,
    focusRecord("phase-pending-close"),
    TIMEZONE,
    COMPLETED_AT,
  );
  const pendingClose = closeDailyFocusDay(
    pending.state,
    {
      timezone: TIMEZONE,
      id: "close-pending",
      reflection: "Không được đóng.",
      nextStep: "",
      activeFocus: false,
    },
    COMPLETED_AT + 1_000,
  );
  assert.equal(pendingClose.changed, false);
  assert.equal(pendingClose.reason, "pending_check_ins");
  assert.equal(pendingClose.state.days[0].close, null);
});

test("a stale close keeps a pre-close pending credit checkable", () => {
  const base = plannedState().state;
  const closeAt = COMPLETED_AT + 1_000;
  const closedBranch = closeDailyFocusDay(
    base,
    {
      timezone: TIMEZONE,
      id: "close-stale",
      reflection: "Tab này chưa thấy completion.",
      nextStep: "",
    },
    closeAt,
  ).state;
  const creditBranch = recordDailyFocusCompletion(
    base,
    focusRecord("phase-before-stale-close"),
    TIMEZONE,
    COMPLETED_AT,
  ).state;
  const merged = mergeDailyFocusStates(
    closedBranch,
    creditBranch,
    closeAt,
  );

  assert.equal(merged.days[0].close.id, "close-stale");
  assert.equal(merged.phaseCredits.length, 1);
  assert.equal(merged.phaseCredits[0].outcome, null);

  const checkedIn = checkInDailyFocusCompletion(
    merged,
    {
      phaseId: "phase-before-stale-close",
      outcome: DAILY_FOCUS_OUTCOMES.progress,
      note: "Đã xử lý sau khi đồng bộ.",
    },
    closeAt + 1_000,
  );
  assert.equal(checkedIn.changed, true);
  assert.equal(checkedIn.state.phaseCredits[0].outcome, "progress");
  assert.equal(checkedIn.state.days[0].close.id, "close-stale");
});

test("earliest concurrent check-in wins and merge order is commutative", () => {
  const pending = recordDailyFocusCompletion(
    plannedState().state,
    focusRecord("phase-concurrent-check-in"),
    TIMEZONE,
    COMPLETED_AT,
  ).state;
  const earlyAt = COMPLETED_AT + 1_000;
  const lateAt = COMPLETED_AT + 2_000;
  const early = checkInDailyFocusCompletion(
    pending,
    {
      phaseId: "phase-concurrent-check-in",
      outcome: DAILY_FOCUS_OUTCOMES.progress,
      note: "Check-in đầu tiên",
    },
    earlyAt,
  ).state;
  const late = checkInDailyFocusCompletion(
    pending,
    {
      phaseId: "phase-concurrent-check-in",
      outcome: DAILY_FOCUS_OUTCOMES.blocked,
      note: "Check-in đến sau",
    },
    lateAt,
  ).state;

  const leftRight = mergeDailyFocusStates(early, late, lateAt);
  const rightLeft = mergeDailyFocusStates(late, early, lateAt);
  assert.deepEqual(leftRight, rightLeft);
  assert.equal(
    leftRight.phaseCredits[0].outcome,
    DAILY_FOCUS_OUTCOMES.progress,
  );
  assert.equal(leftRight.phaseCredits[0].checkedInAt, earlyAt);
  assert.equal(leftRight.phaseCredits[0].note, "Check-in đầu tiên");
});

test("invalid optional check-in and close data preserve their parent records", () => {
  const credited = recordDailyFocusCompletion(
    plannedState().state,
    focusRecord("phase-invalid-optional"),
    TIMEZONE,
    COMPLETED_AT,
  ).state;
  const invalidCheckIn = normalizeDailyFocusState(
    {
      ...credited,
      phaseCredits: [
        {
          ...credited.phaseCredits[0],
          outcome: DAILY_FOCUS_OUTCOMES.progress,
          checkedInAt: COMPLETED_AT + 1_000,
          note: "x".repeat(501),
        },
      ],
    },
    COMPLETED_AT + 1_000,
  );
  assert.equal(invalidCheckIn.phaseCredits.length, 1);
  assert.equal(invalidCheckIn.phaseCredits[0].outcome, null);
  assert.equal(invalidCheckIn.phaseCredits[0].checkedInAt, null);
  assert.equal(invalidCheckIn.phaseCredits[0].note, "");

  const planned = plannedState().state;
  const invalidClose = normalizeDailyFocusState(
    {
      ...planned,
      days: [
        {
          ...planned.days[0],
          close: {
            id: "invalid-optional-close",
            closedAt: NOW + 1_000,
            reflection: "x".repeat(1_001),
            nextStep: "",
          },
        },
      ],
    },
    NOW + 1_000,
  );
  assert.equal(invalidClose.days.length, 1);
  assert.equal(invalidClose.days[0].plan.todoId, 7);
  assert.equal(invalidClose.days[0].close, null);
});

test("retention keeps exactly 400 local dates and rejects tomorrow", () => {
  const millisecondsPerDay = 24 * 60 * 60 * 1_000;
  const earliestAt =
    NOW - (DAILY_FOCUS_RETENTION_DAYS - 1) * millisecondsPerDay;
  const expiredAt =
    NOW - DAILY_FOCUS_RETENTION_DAYS * millisecondsPerDay;
  const tomorrowAt = NOW + millisecondsPerDay;
  const earliest = plannedState(earliestAt).state;
  const expired = plannedState(expiredAt).state;
  const tomorrow = plannedState(tomorrowAt).state;

  const earliestCredit = recordDailyFocusCompletion(
    createDailyFocusState(),
    focusRecord("phase-earliest", earliestAt + 60_000),
    TIMEZONE,
    earliestAt + 60_000,
  ).state;
  const expiredCredit = recordDailyFocusCompletion(
    createDailyFocusState(),
    focusRecord("phase-expired", expiredAt + 60_000),
    TIMEZONE,
    expiredAt + 60_000,
  ).state;
  const tomorrowCredit = recordDailyFocusCompletion(
    createDailyFocusState(),
    focusRecord("phase-tomorrow", tomorrowAt + 60_000),
    TIMEZONE,
    tomorrowAt + 60_000,
  ).state;

  const normalized = normalizeDailyFocusState(
    {
      version: DAILY_FOCUS_STATE_VERSION,
      days: [
        ...earliest.days,
        ...expired.days,
        ...tomorrow.days,
      ],
      phaseCredits: [
        ...earliestCredit.phaseCredits,
        ...expiredCredit.phaseCredits,
        ...tomorrowCredit.phaseCredits,
      ],
    },
    NOW,
  );
  const earliestDate = localDateForTimestamp(earliestAt, TIMEZONE);

  assert.equal(DAILY_FOCUS_RETENTION_DAYS, 400);
  assert.deepEqual(
    normalized.days.map((day) => day.localDate),
    [earliestDate],
  );
  assert.deepEqual(
    normalized.phaseCredits.map((credit) => credit.id),
    ["phase-earliest"],
  );
});

test("closing a day locks its plan and rejects later phase credit", () => {
  const closedAt = NOW + 5_000;
  const closed = closeDailyFocusDay(
    plannedState().state,
    {
      timezone: TIMEZONE,
      id: "close-lock",
      reflection: "Dừng công việc hôm nay.",
      nextStep: "",
    },
    closedAt,
  );
  assert.equal(closed.changed, true);

  const duplicateClose = closeDailyFocusDay(
    closed.state,
    {
      timezone: TIMEZONE,
      id: "close-later",
      reflection: "Không được ghi đè.",
      nextStep: "",
    },
    closedAt + 1_000,
  );
  assert.equal(duplicateClose.reason, "already_closed");

  const changedPlan = setDailyFocusPlan(
    closed.state,
    {
      timezone: TIMEZONE,
      todoId: 8,
      todoTitle: "Todo khác",
      nextAction: "Không được thay",
      targetSessions: 1,
      mutationId: "plan-later",
    },
    closedAt + 1_000,
  );
  assert.equal(changedPlan.reason, "day_closed");
  assert.equal(
    findDailyFocusDay(
      changedPlan.state,
      "2026-07-28",
      TIMEZONE,
      closedAt + 1_000,
    ).plan.todoId,
    7,
  );

  const lateCompletedAt = closedAt + 61_000;
  const lateCredit = recordDailyFocusCompletion(
    changedPlan.state,
    focusRecord("phase-after-close", lateCompletedAt),
    TIMEZONE,
    lateCompletedAt,
  );
  assert.equal(lateCredit.changed, false);
  assert.equal(lateCredit.reason, "day_closed");
});

test("a close discards stale break and run-end receipts created afterward", () => {
  let base = allocateDailyFocusRun(
    plannedState().state,
    { timezone: TIMEZONE, id: "run-before-terminal-close" },
    NOW + 1_000,
  ).state;
  const focusCompletedAt = NOW + 61_000;
  base = recordDailyFocusCompletion(
    base,
    focusRecord("focus-before-terminal-close", focusCompletedAt, {
      automationRunId: "run-before-terminal-close",
    }),
    TIMEZONE,
    focusCompletedAt,
  ).state;
  base = checkInDailyFocusCompletion(
    base,
    {
      phaseId: "focus-before-terminal-close",
      outcome: DAILY_FOCUS_OUTCOMES.progress,
      note: "",
    },
    focusCompletedAt + 1_000,
  ).state;
  const closedAt = focusCompletedAt + 2_000;
  const closed = closeDailyFocusDay(
    base,
    {
      timezone: TIMEZONE,
      id: "terminal-close",
      reflection: "Đã đóng ngày trước mutation stale.",
      nextStep: "",
    },
    closedAt,
  ).state;
  const staleBreak = completeRunBreak(
    base,
    "run-before-terminal-close",
    "break-after-terminal-close",
    closedAt + 1_000,
  ).state;
  const mergedBreak = mergeDailyFocusStates(
    closed,
    staleBreak,
    closedAt + 1_000,
  );
  const mergedCredit = mergedBreak.phaseCredits.find(
    (credit) => credit.id === "focus-before-terminal-close",
  );
  assert.equal(mergedCredit.breakCompletedAt, null);
  assert.equal(
    summarizeDailyFocusDay(
      mergedBreak,
      "2026-07-28",
      TIMEZONE,
      closedAt + 1_000,
    ).plannedSessions,
    0,
  );

  const staleEnd = endIncompleteDailyFocusRun(
    base,
    {
      timezone: TIMEZONE,
      runId: "run-before-terminal-close",
      id: "end-after-terminal-close",
      activeFocus: false,
    },
    closedAt + 1_000,
  ).state;
  const mergedEnd = mergeDailyFocusStates(
    closed,
    staleEnd,
    closedAt + 1_000,
  );
  assert.equal(mergedEnd.days[0].runs[0].end, null);
});

test("wrong versions and malformed plans fail closed", () => {
  assert.deepEqual(
    normalizeDailyFocusState(
      { version: DAILY_FOCUS_STATE_VERSION + 1, days: [{}] },
      NOW,
    ),
    createDailyFocusState(),
  );

  const invalid = setDailyFocusPlan(
    createDailyFocusState(),
    {
      timezone: TIMEZONE,
      todoId: true,
      todoTitle: "Không hợp lệ",
      nextAction: "",
      targetSessions: 99,
      mutationId: "",
    },
    NOW,
  );
  assert.equal(invalid.changed, false);
  assert.equal(invalid.reason, "invalid_plan");
  assert.deepEqual(invalid.state, createDailyFocusState());
});
