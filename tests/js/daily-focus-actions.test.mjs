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
const actionsSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/daily-focus-actions.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./daily-focus-state.js"', JSON.stringify(stateUrl));
const daily = await import(stateUrl);
const { resolveDailyFocusCheckIn } = await import(
  dataModule(actionsSource)
);

const TIMEZONE = "Asia/Ho_Chi_Minh";
const STARTED_AT = Date.parse("2026-07-28T09:00:00+07:00");
const COMPLETED_AT = STARTED_AT + 60_000;
const CHECKED_IN_AT = COMPLETED_AT + 1_000;

function pendingState(phaseId = "phase-action") {
  const result = daily.recordDailyFocusCompletion(
    daily.createDailyFocusState(),
    {
      id: phaseId,
      todoId: 7,
      todoTitle: "Dữ liệu chỉ ở local",
      startedAt: STARTED_AT,
      completedAt: COMPLETED_AT,
      durationSeconds: 60,
    },
    TIMEZONE,
    COMPLETED_AT,
  );
  assert.equal(result.changed, true);
  return result.state;
}

function completionDetails(phaseId = "phase-action") {
  return {
    phaseId,
    outcome: daily.DAILY_FOCUS_OUTCOMES.completionRequested,
    note: "Đã hoàn thành.",
    todoId: 7,
    todoAvailable: true,
  };
}

function assertPending(state, phaseId = "phase-action") {
  assert.equal(state.phaseCredits.length, 1);
  assert.equal(state.phaseCredits[0].id, phaseId);
  assert.equal(state.phaseCredits[0].outcome, null);
  assert.equal(state.phaseCredits[0].checkedInAt, null);
}

test("non-completion outcomes never call the completion callback", async () => {
  for (const outcome of [
    daily.DAILY_FOCUS_OUTCOMES.progress,
    daily.DAILY_FOCUS_OUTCOMES.blocked,
    daily.DAILY_FOCUS_OUTCOMES.continue,
  ]) {
    let callbackCalls = 0;
    const result = await resolveDailyFocusCheckIn(
      pendingState(`phase-${outcome}`),
      {
        phaseId: `phase-${outcome}`,
        outcome,
        note: "",
        todoId: 7,
        todoAvailable: true,
      },
      {
        now: CHECKED_IN_AT,
        onRequestTodoCompletion: async () => {
          callbackCalls += 1;
          throw new Error("must not be called");
        },
      },
    );

    assert.equal(callbackCalls, 0, outcome);
    assert.equal(result.changed, true, outcome);
    assert.equal(result.reason, "checked_in", outcome);
    assert.equal(result.requestSubmitted, false, outcome);
    assert.equal(result.state.phaseCredits[0].outcome, outcome);
  }
});

test("an unavailable Todo leaves completion pending and retryable", async () => {
  const pending = pendingState();
  let callbackCalls = 0;
  const unavailable = await resolveDailyFocusCheckIn(
    pending,
    {
      ...completionDetails(),
      todoAvailable: false,
    },
    {
      now: CHECKED_IN_AT,
      onRequestTodoCompletion: async () => {
        callbackCalls += 1;
        return { submitted: true };
      },
    },
  );

  assert.equal(callbackCalls, 0);
  assert.equal(unavailable.changed, false);
  assert.equal(unavailable.reason, "todo_unavailable");
  assert.equal(unavailable.requestSubmitted, false);
  assert.deepEqual(unavailable.state, pending);
  assertPending(unavailable.state);

  const retry = await resolveDailyFocusCheckIn(
    unavailable.state,
    completionDetails(),
    {
      now: CHECKED_IN_AT,
      onRequestTodoCompletion: async () => ({ submitted: true }),
    },
  );
  assert.equal(retry.changed, true);
  assert.equal(
    retry.state.phaseCredits[0].outcome,
    daily.DAILY_FOCUS_OUTCOMES.completionRequested,
  );
});

test("callback failure or throw leaves completion pending and retryable", async () => {
  for (const mode of ["failed", "thrown"]) {
    const phaseId = `phase-${mode}`;
    const pending = pendingState(phaseId);
    const callbackArguments = [];
    const failed = await resolveDailyFocusCheckIn(
      pending,
      completionDetails(phaseId),
      {
        now: CHECKED_IN_AT,
        onRequestTodoCompletion: async (...args) => {
          callbackArguments.push(args);
          if (mode === "thrown") throw new Error("expected failure");
          return { submitted: false, reason: "not_submitted" };
        },
      },
    );

    assert.deepEqual(callbackArguments, [[7]], mode);
    assert.equal(failed.changed, false, mode);
    assert.equal(failed.reason, "completion_request_failed", mode);
    assert.equal(failed.requestSubmitted, false, mode);
    assert.deepEqual(failed.state, pending, mode);
    assertPending(failed.state, phaseId);

    const retry = await resolveDailyFocusCheckIn(
      failed.state,
      completionDetails(phaseId),
      {
        now: CHECKED_IN_AT,
        onRequestTodoCompletion: async () => ({ submitted: true }),
      },
    );
    assert.equal(retry.changed, true, mode);
    assert.equal(retry.requestSubmitted, true, mode);
  }
});

test("successful completion sends only the Todo ID and records the outcome once", async () => {
  const callbackArguments = [];
  const callback = async (...args) => {
    callbackArguments.push(args);
    return { submitted: true };
  };
  const first = await resolveDailyFocusCheckIn(
    pendingState(),
    completionDetails(),
    {
      now: CHECKED_IN_AT,
      onRequestTodoCompletion: callback,
    },
  );

  assert.deepEqual(callbackArguments, [[7]]);
  assert.equal(first.changed, true);
  assert.equal(first.reason, "checked_in");
  assert.equal(first.requestSubmitted, true);
  assert.equal(first.state.phaseCredits.length, 1);
  assert.equal(
    first.state.phaseCredits[0].outcome,
    daily.DAILY_FOCUS_OUTCOMES.completionRequested,
  );
  assert.equal(first.state.phaseCredits[0].note, "Đã hoàn thành.");

  const duplicate = await resolveDailyFocusCheckIn(
    first.state,
    completionDetails(),
    {
      now: CHECKED_IN_AT + 1_000,
      onRequestTodoCompletion: callback,
    },
  );
  assert.equal(duplicate.changed, false);
  assert.equal(duplicate.reason, "already_checked_in");
  assert.equal(duplicate.requestSubmitted, false);
  assert.deepEqual(callbackArguments, [[7]]);
  assert.equal(duplicate.state.phaseCredits.length, 1);
  assert.equal(
    duplicate.state.phaseCredits[0].outcome,
    daily.DAILY_FOCUS_OUTCOMES.completionRequested,
  );
});
