import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/view.js",
    import.meta.url,
  ),
  "utf8",
);
const uiUrl = dataModule("export function element() { throw new Error('not injected'); }");
const { createTodayCockpitView } = await import(dataModule(
  rawSource.replace('"../../ui.js"', JSON.stringify(uiUrl)),
));

class FakeNode {
  constructor(tag = "div") {
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.tagName = tag;
    this.textContent = "";
    this.type = "";
    this.value = "";
  }

  append(...nodes) {
    this.children.push(...nodes);
  }

  replaceChildren(...nodes) {
    this.children = [...nodes];
  }
}

function fixture() {
  const ids = [
    "todayBriefSummary",
    "todayStartFocus",
    "dashboardUpdatedAt",
    "todayCockpitNextEvent",
    "todayCockpitStatus",
    "todayDailyTarget",
    "todayDate",
    "todayFocusSessions",
    "todayFocusState",
    "todayFocusTarget",
    "todayFocusTodo",
    "todayPlanSummary",
    "todayPriorityHint",
    "todayPriorityTodo",
    "todayRelatedProjects",
    "todaySecretaryDecisions",
    "todaySecretaryFreshness",
    "todaySecretaryResearchResults",
    "todaySecretarySuggestions",
    "todaySecretaryWorkflowStatus",
    "todaySecretaryWorkResults",
  ];
  const elements = new Map(ids.map((id) => [id, new FakeNode()]));
  const documentRef = {
    createElement(tag) { return new FakeNode(tag); },
  };
  return {
    documentRef,
    elements,
    elementById(id) {
      const node = elements.get(id);
      if (!node) throw new Error(`missing ${id}`);
      return node;
    },
  };
}

function snapshot() {
  return {
    calendar: {
      ongoing: false,
      startAt: Date.parse("2026-08-17T09:00:00+07:00"),
      title: "Lịch <local>",
    },
    dailyTarget: { completedSessions: 1, status: "in_progress", targetSessions: 3 },
    focus: {
      activeTodoTitle: "Todo local",
      completedSessions: 1,
      dailyPlanTarget: 2,
      mode: "focus",
      remainingSeconds: 600,
      running: true,
      sessionActive: true,
    },
    relatedProjects: [{
      id: 9,
      milestone: { sequence: 1, status: "pending", title: "Mốc <A>" },
      status: "active",
      title: "Project <A>",
    }],
    automation: [{
      freshness: "stale", lastFinishedAt: Date.parse("2026-08-16T10:00:00Z"),
      outcomeCode: "completed", workflow: "daily_review",
    }],
    briefingFreshness: "stale",
    researchResults: [],
    selectedTodo: { dueAt: "2026-08-18", id: 7, title: "Todo <A>" },
    timezone: "Asia/Ho_Chi_Minh",
    todos: [{ dueAt: "2026-08-18", id: 7, title: "Todo <A>" }],
    suggestions: [],
    workResults: [],
  };
}

test("Today Cockpit view renders local context text-only and keeps selection", () => {
  const testView = fixture();
  const view = createTodayCockpitView(testView);
  view.render(snapshot(), Date.parse("2026-08-17T08:00:00+07:00"));

  const select = testView.elements.get("todayPriorityTodo");
  assert.equal(select.value, "7");
  assert.equal(select.children.length, 2);
  assert.equal(select.children[1].textContent, "#7 Todo <A>");
  assert.equal(
    testView.elements.get("todayPlanSummary").children[0].textContent,
    "Todo <A>",
  );
  assert.match(testView.elements.get("todayBriefSummary").textContent, /Lịch <local>/u);
  const focusButton = testView.elements.get("todayStartFocus");
  assert.equal(focusButton.textContent, "Mở Tập trung");
  assert.equal(focusButton.dataset.startTodayFocus, "false");
  const projectList = testView.elements.get("todayRelatedProjects").children[0];
  assert.equal(projectList.children[0].children[0].textContent, "Project <A>");
  assert.match(testView.elements.get("todayFocusState").textContent, /đang chạy/u);
  assert.match(testView.elements.get("todaySecretaryFreshness").textContent, /đã cũ/u);
  assert.equal(
    testView.elements.get("todaySecretaryWorkflowStatus").children[0]
      .children[0].children[0].textContent,
    "Báo cáo ngày",
  );
  const workflow = testView.elements.get("todaySecretaryWorkflowStatus").children[0].children[0];
  assert.match(workflow.children[2].textContent, /Hoàn tất: .*Mã kết quả: completed/u);
  assert.equal(rawSource.includes("innerHTML"), false);
});

test("Today marks retained briefing offline after a failed refresh", () => {
  const testView = fixture();
  const view = createTodayCockpitView(testView);
  view.render(snapshot());
  view.setReady({ secretaryFailed: true, automationFailed: true });
  view.render(snapshot());
  assert.match(testView.elements.get("todaySecretaryFreshness").textContent, /offline/u);
  const workflow = testView.elements.get("todaySecretaryWorkflowStatus").children[0].children[0];
  assert.equal(workflow.dataset.freshness, "offline");
  assert.equal(testView.elements.get("todayCockpitStatus").dataset.kind, "warning");
});

test("Today Cockpit view preserves priority select nodes during same-data refresh", () => {
  const testView = fixture();
  const view = createTodayCockpitView(testView);
  const value = snapshot();
  value.focus.running = false;
  value.focus.sessionActive = false;
  view.render(value, Date.parse("2026-08-17T08:00:00+07:00"));
  const focusButton = testView.elements.get("todayStartFocus");
  assert.equal(focusButton.hidden, false);
  assert.equal(focusButton.textContent, "Bắt đầu tập trung");
  assert.equal(focusButton.dataset.startTodayFocus, "true");
  const firstOptions = testView.elements.get("todayPriorityTodo").children;
  view.render(value, Date.parse("2026-08-17T08:01:00+07:00"));
  assert.equal(testView.elements.get("todayPriorityTodo").children, firstOptions);
});

test("Today guided empty waits for data and its only CTA navigates without a write", () => {
  const testView = fixture();
  const view = createTodayCockpitView(testView);
  const emptySnapshot = {
    ...snapshot(),
    calendar: null,
    relatedProjects: [],
    selectedTodo: null,
    todos: [],
  };

  view.render(emptySnapshot, Date.now(), { dataReady: false });
  assert.equal(
    testView.elements.get("todayPlanSummary").children[0].textContent,
    "Đang đọc công việc hôm nay…",
  );

  view.render(emptySnapshot, Date.now(), { dataReady: true });
  assert.equal(testView.elements.get("todayStartFocus").hidden, true);
  const empty = testView.elements.get("todayPlanSummary").children[0];
  assert.equal(empty.dataset.guidedEmptyState, "today");
  assert.equal(empty.children[0].textContent, "Bạn chưa có kế hoạch cho hôm nay.");
  assert.equal(empty.children.at(-1).dataset.openPanel, "todos");
  assert.equal(empty.children.filter((node) => node.tagName === "button").length, 1);
  assert.doesNotMatch(rawSource, /stageAction|method:\s*["']POST/u);
});
