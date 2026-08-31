import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeElement {
  constructor() {
    this.children = [];
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.textContent = "";
    this.value = "";
    this.listeners = new Map();
  }

  addEventListener(type, handler) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(handler);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, handler) {
    this.listeners.set(
      type,
      (this.listeners.get(type) ?? []).filter((item) => item !== handler),
    );
  }

  dispatch(type) {
    for (const handler of this.listeners.get(type) ?? []) {
      handler({ target: this, type });
    }
  }

  append(...children) {
    this.children.push(...children);
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }
}

const ELEMENT_IDS = [
  "dailyFocusDate",
  "dailyFocusTodoSelect",
  "dailyFocusNextAction",
  "dailyFocusTargetSessions",
  "saveDailyFocusButton",
  "startDailyFocusButton",
  "endDailyFocusRunButton",
  "dailyFocusSummary",
  "dailyFocusStatus",
  "focusCheckInCard",
  "focusCheckInStatus",
  "dailyCloseSummary",
  "dailyCloseReflection",
  "dailyCloseNextStep",
  "closeDailyFocusButton",
  "dailyCloseStatus",
  "progressReportPeriod",
  "progressReportAnchor",
  "progressReportRange",
  "progressReportSummary",
  "progressReportBreakdown",
  "progressReportStatus",
];

function model(overrides = {}) {
  const { today: todayOverrides = {}, ...modelOverrides } = overrides;
  return {
    timezone: "Asia/Ho_Chi_Minh",
    localDate: "2026-08-05",
    candidates: [{ id: 7, title: "Chuẩn bị báo cáo" }],
    today: {
      plan: {
        todoId: 7,
        todoTitle: "Chuẩn bị báo cáo",
        nextAction: "Viết phần kết luận",
        targetSessions: 4,
        mutationId: "plan-view",
      },
      close: null,
      sessions: 1,
      plannedSessions: 1,
      targetSessions: 4,
      currentRun: {
        id: "daily-run-one",
        todoId: 7,
        todoTitle: "Chuẩn bị báo cáo",
        targetSessions: 4,
        completedSessions: 1,
        remainingSessions: 3,
      },
      runs: [],
      durationSeconds: 25 * 60,
      checkedIn: 0,
      metTarget: false,
      ...todayOverrides,
    },
    pendingCredit: null,
    focusActive: false,
    autoRunActive: false,
    autoRunAwaitingBreak: false,
    reportPeriod: "week",
    reportAnchor: "2026-08-05",
    report: null,
    status: { daily: "", checkIn: "", close: "", report: "" },
    ...modelOverrides,
  };
}

test("keeps goal editing open during a run and exposes resume or append actions", async () => {
  const originalDocument = globalThis.document;
  const originalElements = globalThis.__dailyFocusViewElements;
  const elements = new Map(
    ELEMENT_IDS.map((id) => [id, new FakeElement()]),
  );
  globalThis.__dailyFocusViewElements = elements;
  globalThis.document = {
    createElement: () => new FakeElement(),
  };

  try {
    const uiUrl = dataModule(`
      export function element(id) {
        return globalThis.__dailyFocusViewElements.get(id);
      }
    `);
    const viewSource = (
      await readFile(
        new URL(
          "../../src/interfaces/static/js/daily-focus-view.js",
          import.meta.url,
        ),
        "utf8",
      )
    ).replace('"./ui.js"', JSON.stringify(uiUrl));
    const view = await import(dataModule(viewSource));

    view.renderDailyFocusView(model({ autoRunActive: true }));
    for (const id of [
      "dailyFocusTodoSelect",
      "dailyFocusTargetSessions",
      "startDailyFocusButton",
      "closeDailyFocusButton",
    ]) {
      assert.equal(elements.get(id).disabled, true, id);
    }
    assert.equal(elements.get("dailyFocusNextAction").disabled, false);
    assert.equal(elements.get("saveDailyFocusButton").disabled, false);
    assert.equal(
      elements.get("saveDailyFocusButton").textContent,
      "Lưu thay đổi mục tiêu",
    );
    assert.equal(
      elements.get("startDailyFocusButton").textContent,
      "Chuỗi Pomodoro đang tự chạy",
    );
    assert.equal(elements.get("endDailyFocusRunButton").hidden, false);
    assert.equal(elements.get("endDailyFocusRunButton").disabled, true);
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /chuỗi tự động đang chạy/u,
    );

    view.renderDailyFocusView(
      model({ focusActive: true, autoRunActive: false }),
    );
    assert.equal(elements.get("endDailyFocusRunButton").hidden, false);
    assert.equal(elements.get("endDailyFocusRunButton").disabled, true);
    assert.equal(
      elements.get("endDailyFocusRunButton").textContent,
      "Dừng Pomodoro trước khi kết thúc đợt",
    );

    view.renderDailyFocusView(
      model({
        autoRunActive: true,
        autoRunAwaitingBreak: true,
        today: {
          plannedSessions: 3,
          sessions: 4,
          targetSessions: 4,
          currentRun: {
            id: "daily-run-one",
            todoId: 7,
            todoTitle: "Chuẩn bị báo cáo",
            targetSessions: 4,
            completedSessions: 3,
            remainingSessions: 1,
          },
          metTarget: false,
        },
      }),
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /3\/4 phiên theo kế hoạch hoàn chỉnh/u,
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /đang nghỉ để hoàn tất phiên hiện tại/u,
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /đợt hiện tại còn 1\/4 phiên/u,
    );

    view.renderDailyFocusView(model({ autoRunActive: false }));
    assert.equal(elements.get("dailyFocusTodoSelect").disabled, true);
    assert.equal(elements.get("dailyFocusTargetSessions").disabled, true);
    assert.equal(elements.get("dailyFocusNextAction").disabled, false);
    assert.equal(elements.get("saveDailyFocusButton").disabled, false);
    assert.equal(elements.get("startDailyFocusButton").disabled, false);
    assert.equal(elements.get("endDailyFocusRunButton").hidden, false);
    assert.equal(elements.get("endDailyFocusRunButton").disabled, false);
    assert.equal(
      elements.get("startDailyFocusButton").textContent,
      "Tiếp tục 3 phiên còn lại",
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /1\/4 phiên theo kế hoạch hoàn chỉnh/u,
    );

    view.renderDailyFocusView(model({ candidates: [] }));
    assert.equal(elements.get("startDailyFocusButton").disabled, true);
    assert.equal(elements.get("endDailyFocusRunButton").disabled, false);
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /Việc không còn trong danh sách đang làm; có thể kết thúc đợt dở/u,
    );

    view.renderDailyFocusView(
      model({
        today: {
          plannedSessions: 1,
          sessions: 3,
          targetSessions: 1,
          currentRun: null,
          endedRuns: 1,
          abandonedSessions: 3,
          metTarget: true,
        },
      }),
    );
    assert.equal(elements.get("dailyFocusTodoSelect").disabled, false);
    assert.equal(elements.get("dailyFocusTargetSessions").disabled, false);
    assert.equal(elements.get("endDailyFocusRunButton").hidden, true);
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /1\/1 phiên theo kế hoạch hoàn chỉnh/u,
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /đã kết thúc sớm 1 đợt, bỏ 3 phiên chưa làm/u,
    );

    view.renderDailyFocusView(
      model({
        today: {
          plannedSessions: 4,
          sessions: 6,
          targetSessions: 4,
          currentRun: null,
          metTarget: true,
        },
      }),
    );
    elements.get("dailyFocusTargetSessions").value = "2";
    view.renderDailyFocusView(
      model({
        today: {
          plannedSessions: 4,
          sessions: 6,
          targetSessions: 4,
          currentRun: null,
          metTarget: true,
        },
      }),
    );
    assert.equal(elements.get("dailyFocusTodoSelect").disabled, false);
    assert.equal(elements.get("dailyFocusTargetSessions").disabled, false);
    assert.equal(elements.get("startDailyFocusButton").disabled, false);
    assert.equal(elements.get("endDailyFocusRunButton").hidden, true);
    assert.equal(
      elements.get("startDailyFocusButton").textContent,
      "Chạy thêm 2 phiên",
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /4\/4 phiên theo kế hoạch hoàn chỉnh/u,
    );
    assert.match(
      elements.get("dailyFocusSummary").textContent,
      /6 lượt tập trung tổng/u,
    );
  } finally {
    globalThis.document = originalDocument;
    globalThis.__dailyFocusViewElements = originalElements;
  }
});

test("view binding removes every listener before remount", async () => {
  const originalElements = globalThis.__dailyFocusViewElements;
  const elements = new Map(
    ELEMENT_IDS.map((id) => [id, new FakeElement()]),
  );
  globalThis.__dailyFocusViewElements = elements;
  try {
    const uiUrl = dataModule(`
      export function element(id) {
        return globalThis.__dailyFocusViewElements.get(id);
      }
    `);
    const source = (
      await readFile(
        new URL(
          "../../src/interfaces/static/js/daily-focus-view.js",
          import.meta.url,
        ),
        "utf8",
      )
    ).replace('"./ui.js"', JSON.stringify(uiUrl));
    const view = await import(dataModule(`${source}\n// lifecycle`));
    let starts = 0;
    const unbind = view.bindDailyFocusView({
      onCheckIn() {},
      onCloseDay() {},
      onEndCurrentRun() {},
      onPlanDraftChange() {},
      onReportChange() {},
      onSavePlan() {},
      onStartFocus() { starts += 1; },
    });
    elements.get("startDailyFocusButton").dispatch("click");
    assert.equal(starts, 1);
    unbind();
    elements.get("startDailyFocusButton").dispatch("click");
    assert.equal(starts, 1);
  } finally {
    globalThis.__dailyFocusViewElements = originalElements;
  }
});
