import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

async function flushAsyncHandler() {
  await Promise.resolve();
  await Promise.resolve();
}

let fixtureSequence = 0;

async function createFixture() {
  const originalDateNow = Date.now;
  const originalWindow = globalThis.window;
  const originalDocument = globalThis.document;
  const now = Date.parse("2026-08-05T09:00:00+07:00");
  let autoRunActive = false;
  let confirmResult = true;
  let focusSessionActive = false;
  Date.now = () => now;
  globalThis.window = {
    addEventListener() {},
    confirm: () => confirmResult,
    setInterval: () => 1,
  };
  globalThis.document = {
    addEventListener() {},
    hidden: false,
  };
  const token = `daily-focus-controller-${fixtureSequence += 1}`;
  const fixtureModule = (source) => dataModule(`${source}\n// ${token}`);

  const stateUrl = await moduleGraphDataUrl(
    new URL(
      "../../src/interfaces/static/js/daily-focus-state.js",
      import.meta.url,
    ),
  );
  const state = await import(stateUrl);
  const timezone = state.currentBrowserTimezone();
  let initialState = state.setDailyFocusPlan(
    state.createDailyFocusState(),
    {
      timezone,
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      nextAction: "Viết phần kết luận",
      targetSessions: 4,
      mutationId: "plan-auto-run",
    },
    now - 60 * 60 * 1000,
  ).state;
  initialState = state.allocateDailyFocusRun(
    initialState,
    { timezone, id: "daily-run-one" },
    now - 55 * 60 * 1000,
  ).state;
  initialState = state.recordDailyFocusCompletion(
    initialState,
    {
      id: "phase-planned-before-run",
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      automationRunId: "daily-run-one",
      startedAt: now - 51 * 60 * 1000,
      completedAt: now - 50 * 60 * 1000,
      durationSeconds: 60,
    },
    timezone,
    now,
  ).state;
  initialState = state.recordDailyFocusCompletion(
    initialState,
    {
      id: "phase-manual-same-todo",
      todoId: 7,
      todoTitle: "Chuẩn bị báo cáo",
      startedAt: now - 41 * 60 * 1000,
      completedAt: now - 40 * 60 * 1000,
      durationSeconds: 60,
    },
    timezone,
    now,
  ).state;
  initialState = state.recordDailyFocusCompletion(
    initialState,
    {
      id: "phase-free-focus",
      todoId: null,
      todoTitle: null,
      startedAt: now - 31 * 60 * 1000,
      completedAt: now - 30 * 60 * 1000,
      durationSeconds: 60,
    },
    timezone,
    now,
  ).state;

  const actionsUrl = fixtureModule(`
    export async function resolveDailyFocusCheckIn(currentState) {
      return { state: currentState, changed: false, reason: "unused" };
    }
  `);
  const reportUrl = fixtureModule(`
    export function aggregateDailyFocusReport() { return null; }
  `);
  const storageUrl = fixtureModule(`
    let storedState = ${JSON.stringify(initialState)};
    let saveCount = 0;
    export function loadDailyFocusState() {
      return {
        state: storedState,
        reason: "loaded",
        storageAvailable: true,
      };
    }
    export function saveDailyFocusState(nextState) {
      saveCount += 1;
      storedState = nextState;
      return { state: storedState, persisted: true, reason: "saved" };
    }
    export function capturedState() { return storedState; }
    export function capturedSaveCount() { return saveCount; }
  `);
  const eventsUrl = fixtureModule(`
    let completionListener = null;
    export function subscribeFocusSessionCompletions(listener) {
      completionListener = listener;
      return () => { completionListener = null; };
    }
    export function emitFocusCompletion(record) {
      completionListener?.({ record });
    }
  `);
  const pomodoroEventsUrl = fixtureModule(`
    export const POMODORO_EVENTS = Object.freeze({
      phaseCompleted: "phase_completed",
      cycleReset: "cycle_reset",
      automationCancelled: "automation_cancelled",
    });
    let listener = null;
    export function subscribePomodoroEvents(nextListener) {
      listener = nextListener;
      return () => { listener = null; };
    }
    export function emitPomodoroEvent(event) {
      listener?.(event);
    }
  `);
  const pomodoroStateUrl = fixtureModule(`
    export const POMODORO_MODES = Object.freeze({
      focus: "focus",
      shortBreak: "short_break",
      longBreak: "long_break",
    });
  `);
  const viewUrl = fixtureModule(`
    let handlers = null;
    const renders = [];
    const planInput = {
      todoId: "7",
      nextAction: "Viết phần kết luận",
      targetSessions: "4",
    };
    export function bindDailyFocusView(nextHandlers) { handlers = nextHandlers; }
    export function readDailyCloseInput() {
      return { reflection: "", nextStep: "" };
    }
    export function readDailyFocusCheckInNote() { return ""; }
    export function readDailyFocusPlanInput() { return { ...planInput }; }
    export function setPlanInput(nextInput) {
      Object.assign(planInput, nextInput);
    }
    export function readProgressReportInput() {
      return { period: "week", anchorDate: "2026-08-05" };
    }
    export function renderDailyFocusView(model) { renders.push(model); }
    export function capturedHandlers() { return handlers; }
    export function capturedRenders() { return renders; }
  `);
  const controllerSource = (
    await readFile(
      new URL(
        "../../src/interfaces/static/js/daily-focus.js",
        import.meta.url,
      ),
      "utf8",
    )
  )
    .replace('"./daily-focus-state.js"', JSON.stringify(stateUrl))
    .replace('"./daily-focus-actions.js"', JSON.stringify(actionsUrl))
    .replace('"./daily-focus-storage.js"', JSON.stringify(storageUrl))
    .replace('"./daily-focus-report.js"', JSON.stringify(reportUrl))
    .replace('"./focus-session-events.js"', JSON.stringify(eventsUrl))
    .replace(
      '"./pomodoro-events.js"',
      JSON.stringify(pomodoroEventsUrl),
    )
    .replace('"./pomodoro-state.js"', JSON.stringify(pomodoroStateUrl))
    .replace('"./daily-focus-view.js"', JSON.stringify(viewUrl));
  const controller = await import(fixtureModule(controllerSource));
  const events = await import(eventsUrl);
  const pomodoroEvents = await import(pomodoroEventsUrl);
  const storage = await import(storageUrl);
  const view = await import(viewUrl);
  const startRequests = [];

  controller.updateDailyFocusTodoOptions([
    { id: 7, title: "Chuẩn bị báo cáo" },
  ]);
  controller.initializeDailyFocus({
    async onStartFocus(request) {
      startRequests.push(request);
      return { started: true, reason: "started" };
    },
    isFocusSessionActive: () => focusSessionActive,
    isAutoRunActive: () => autoRunActive,
    isAutoRunAwaitingBreak: () => false,
  });

  return {
    controller,
    events,
    now,
    pomodoroEvents,
    startRequests,
    state,
    storage,
    timezone,
    view,
    emitCompletedBreak({
      runId = "daily-run-one",
      phaseId,
      completedAt,
      mode = "short_break",
    }) {
      pomodoroEvents.emitPomodoroEvent({
        type: pomodoroEvents.POMODORO_EVENTS.phaseCompleted,
        cause: "timer",
        occurredAt: completedAt,
        previous: {
          mode,
          phaseId,
          autoRun: {
            runId,
            todoId: 7,
            awaitingBreak: true,
          },
        },
        current: {
          mode: "focus",
          phaseId: null,
          autoRun: null,
        },
        transition: {
          completedMode: mode,
          nextMode: "focus",
          phaseId,
        },
      });
    },
    setAutoRunActive(value) {
      autoRunActive = value;
    },
    setConfirmResult(value) {
      confirmResult = value;
    },
    setFocusSessionActive(value) {
      focusSessionActive = value;
    },
    restore() {
      Date.now = originalDateNow;
      globalThis.window = originalWindow;
      globalThis.document = originalDocument;
    },
  };
}

test("resumes only the unfinished run and lets the goal change without resetting its budget", async () => {
  const fixture = await createFixture();
  try {
    let summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(summary.plannedSessions, 0);
    assert.equal(summary.currentRun.remainingSessions, 4);

    const savesBeforeBreak = fixture.storage.capturedSaveCount();
    fixture.emitCompletedBreak({
      phaseId: "break-before-resume",
      completedAt: fixture.now - 49 * 60 * 1000,
      mode: "short_break",
    });
    summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(fixture.storage.capturedSaveCount(), savesBeforeBreak + 1);
    assert.equal(summary.plannedSessions, 1);
    assert.equal(summary.currentRun.remainingSessions, 3);

    for (const type of [
      fixture.pomodoroEvents.POMODORO_EVENTS.cycleReset,
      fixture.pomodoroEvents.POMODORO_EVENTS.automationCancelled,
    ]) {
      fixture.pomodoroEvents.emitPomodoroEvent({
        type,
        cause: "user",
        occurredAt: fixture.now - 48 * 60 * 1000,
        previous: {
          mode: "short_break",
          phaseId: `ignored-${type}`,
          autoRun: {
            runId: "daily-run-one",
            todoId: 7,
            awaitingBreak: true,
          },
        },
        transition: { phaseId: `ignored-${type}` },
      });
    }
    summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(fixture.storage.capturedSaveCount(), savesBeforeBreak + 1);
    assert.equal(summary.plannedSessions, 1);

    fixture.view.capturedHandlers().onStartFocus();
    await flushAsyncHandler();

    assert.equal(
      fixture.startRequests.length,
      1,
      fixture.view.capturedRenders().at(-1).status.daily,
    );
    assert.deepEqual(
      {
        todoId: fixture.startRequests[0].todoId,
        autoRunId: fixture.startRequests[0].autoRunId,
        autoRunFocusSessions:
          fixture.startRequests[0].autoRunFocusSessions,
        targetSessions: fixture.startRequests[0].targetSessions,
        completedSessions: fixture.startRequests[0].completedSessions,
      },
      {
        todoId: 7,
        autoRunId: "daily-run-one",
        autoRunFocusSessions: 3,
        targetSessions: 4,
        completedSessions: 1,
      },
    );

    fixture.setAutoRunActive(true);
    fixture.view.setPlanInput({
      nextAction: "Rà soát và viết lại phần kết luận",
      targetSessions: "1",
    });
    fixture.view.capturedHandlers().onSavePlan();

    const stored = fixture.storage.capturedState();
    summary = fixture.state.summarizeDailyFocusDay(
      stored,
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(stored.days[0].plan.nextAction, "Rà soát và viết lại phần kết luận");
    assert.equal(summary.targetSessions, 4);
    assert.equal(summary.plannedSessions, 1);
    assert.equal(summary.currentRun.id, "daily-run-one");
    assert.equal(summary.currentRun.remainingSessions, 3);
    assert.match(
      fixture.view.capturedRenders().at(-1).status.daily,
      /số phiên của đợt hiện tại được giữ nguyên/u,
    );
  } finally {
    fixture.restore();
  }
});

test("appends another run after completion and ignores free or manual sessions without a run id", async () => {
  const fixture = await createFixture();
  try {
    fixture.setAutoRunActive(false);
    fixture.emitCompletedBreak({
      phaseId: "break-before-append",
      completedAt: fixture.now - 49 * 60 * 1000,
      mode: "short_break",
    });
    for (let index = 0; index < 3; index += 1) {
      const completedAt = fixture.now - (15 - index * 3) * 60 * 1000;
      fixture.events.emitFocusCompletion({
        id: `phase-auto-${index}`,
        todoId: 7,
        todoTitle: "Chuẩn bị báo cáo",
        automationRunId: "daily-run-one",
        startedAt: completedAt - 60 * 1000,
        completedAt,
        durationSeconds: 60,
      });
      fixture.emitCompletedBreak({
        phaseId: `break-auto-${index}`,
        completedAt: completedAt + 60 * 1000,
        mode: index === 1 ? "long_break" : "short_break",
      });
    }

    let summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(summary.sessions, 6);
    assert.equal(summary.plannedSessions, 4);
    assert.equal(summary.targetSessions, 4);
    assert.equal(summary.currentRun, null);

    fixture.view.setPlanInput({
      todoId: "7",
      nextAction: "Giữ Todo cũ và hoàn thiện bản cuối",
      targetSessions: "2",
    });
    fixture.view.capturedHandlers().onStartFocus();
    await flushAsyncHandler();

    assert.equal(
      fixture.startRequests.length,
      1,
      fixture.view.capturedRenders().at(-1).status.daily,
    );
    const nextRequest = fixture.startRequests[0];
    assert.equal(nextRequest.todoId, 7);
    assert.equal(nextRequest.autoRunFocusSessions, 2);
    assert.notEqual(nextRequest.autoRunId, "daily-run-one");
    assert.equal(nextRequest.targetSessions, 6);
    assert.equal(nextRequest.completedSessions, 4);

    summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(summary.runs.length, 2);
    assert.equal(summary.targetSessions, 6);
    assert.equal(summary.plannedSessions, 4);
    assert.equal(summary.currentRun.id, nextRequest.autoRunId);
    assert.equal(summary.currentRun.remainingSessions, 2);
    assert.match(
      fixture.view.capturedRenders().at(-1).status.daily,
      /Tổng hôm nay là 6 phiên/u,
    );
  } finally {
    fixture.restore();
  }
});

test("ends a stuck inactive-Todo run and starts a new plan without deleting history", async () => {
  const fixture = await createFixture();
  try {
    fixture.emitCompletedBreak({
      phaseId: "break-before-user-end",
      completedAt: fixture.now - 49 * 60 * 1000,
    });
    const creditsBefore = fixture.storage.capturedState().phaseCredits.length;
    fixture.controller.updateDailyFocusTodoOptions([]);

    const stateBeforeEnd = JSON.stringify(fixture.storage.capturedState());
    const savesBeforeEnd = fixture.storage.capturedSaveCount();
    fixture.setAutoRunActive(true);
    fixture.view.capturedHandlers().onEndCurrentRun();
    assert.equal(
      JSON.stringify(fixture.storage.capturedState()),
      stateBeforeEnd,
    );
    assert.equal(fixture.storage.capturedSaveCount(), savesBeforeEnd);
    assert.match(
      fixture.view.capturedRenders().at(-1).status.daily,
      /dừng và đặt lại chuỗi Pomodoro/u,
    );

    fixture.setAutoRunActive(false);
    fixture.setConfirmResult(false);
    fixture.view.capturedHandlers().onEndCurrentRun();
    assert.equal(
      JSON.stringify(fixture.storage.capturedState()),
      stateBeforeEnd,
    );
    assert.equal(fixture.storage.capturedSaveCount(), savesBeforeEnd);
    assert.match(
      fixture.view.capturedRenders().at(-1).status.daily,
      /Đã giữ nguyên đợt hiện tại/u,
    );

    fixture.setConfirmResult(true);
    fixture.view.capturedHandlers().onEndCurrentRun();

    let summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(fixture.storage.capturedState().phaseCredits.length, creditsBefore);
    assert.equal(summary.plannedSessions, 1);
    assert.equal(summary.targetSessions, 1);
    assert.equal(summary.currentRun, null);
    assert.equal(summary.endedRuns, 1);
    assert.equal(summary.abandonedSessions, 3);
    assert.equal(
      fixture.view.capturedRenders().at(-1).today.currentRun,
      null,
    );
    assert.match(
      fixture.view.capturedRenders().at(-1).status.daily,
      /giữ 1 phiên hoàn chỉnh, bỏ 3 phiên chưa làm/u,
    );

    fixture.controller.updateDailyFocusTodoOptions([
      { id: 8, title: "Chuẩn bị slide" },
    ]);
    fixture.view.setPlanInput({
      todoId: "8",
      nextAction: "Tạo slide tóm tắt đầu tiên",
      targetSessions: "2",
    });
    fixture.view.capturedHandlers().onStartFocus();
    await flushAsyncHandler();

    assert.equal(fixture.startRequests.length, 1);
    assert.equal(fixture.startRequests[0].todoId, 8);
    assert.equal(fixture.startRequests[0].autoRunFocusSessions, 2);
    assert.equal(fixture.startRequests[0].targetSessions, 3);
    assert.equal(fixture.startRequests[0].completedSessions, 1);
    summary = fixture.state.summarizeDailyFocusDay(
      fixture.storage.capturedState(),
      "2026-08-05",
      fixture.timezone,
      fixture.now,
    );
    assert.equal(summary.runs.length, 2);
    assert.equal(summary.currentRun.todoId, 8);
    assert.equal(summary.currentRun.remainingSessions, 2);
  } finally {
    fixture.restore();
  }
});
