import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/daily-focus-state.js",
    import.meta.url,
  ),
  "utf8",
);
const daily = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const {
  DAILY_FOCUS_OUTCOMES,
  DAILY_FOCUS_RETENTION_DAYS,
  DAILY_FOCUS_STATE_VERSION,
  checkInDailyFocusCompletion,
  closeDailyFocusDay,
  createDailyFocusState,
  findDailyFocusDay,
  localDateForTimestamp,
  mergeDailyFocusStates,
  normalizeDailyFocusState,
  recordDailyFocusCompletion,
  setDailyFocusPlan,
  summarizeDailyFocusDay,
} = daily;

const TIMEZONE = "Asia/Ho_Chi_Minh";
const NOW = Date.parse("2026-07-28T09:00:00+07:00");
const COMPLETED_AT = NOW + 60_000;

function focusRecord(id = "phase-1", completedAt = COMPLETED_AT) {
  return {
    id,
    todoId: 7,
    todoTitle: "Chuẩn bị báo cáo",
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

test("plan, natural completion, check-in, and close form one local daily loop", () => {
  const planned = plannedState();
  assert.equal(planned.changed, true);
  assert.equal(planned.reason, "saved");
  assert.equal(
    localDateForTimestamp(NOW, TIMEZONE),
    "2026-07-28",
  );

  const credited = recordDailyFocusCompletion(
    planned.state,
    focusRecord(),
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(credited.changed, true);
  assert.equal(credited.reason, "credited");

  const checkedIn = checkInDailyFocusCompletion(
    credited.state,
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
  assert.equal(summary.durationSeconds, 60);
  assert.equal(summary.checkedIn, 1);
  assert.equal(summary.pendingCheckIns, 0);
  assert.equal(summary.metTarget, false);
  assert.equal(summary.close.reflection, "Đã hoàn thành phần quan trọng nhất.");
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
  const mismatched = recordDailyFocusCompletion(
    plannedState().state,
    {
      ...focusRecord("phase-mismatched"),
      todoId: 8,
      todoTitle: "Todo khác",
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
