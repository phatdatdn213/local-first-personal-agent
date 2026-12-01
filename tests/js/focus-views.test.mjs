import assert from "node:assert/strict";
import test from "node:test";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

class FakeElement {
  constructor() {
    this.children = [];
    this.dataset = {};
    this.disabled = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
    this.focused = false;
    this.hidden = false;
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

  append(...children) {
    this.children.push(...children);
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  dispatch(type) {
    for (const handler of this.listeners.get(type) ?? []) {
      handler({ target: this, type });
    }
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  focus() {
    this.focused = true;
  }
}

function elementsFor(ids) {
  return new Map(ids.map((id) => [id, new FakeElement()]));
}

test("Pomodoro view renders status and owns removable control listeners", async () => {
  const module = await importModuleGraph(
    new URL("../../src/interfaces/static/js/pomodoro-view.js", import.meta.url),
  );
  const ids = [
    "dashboardFocusClock",
    "dashboardFocusPhase",
    "dashboardFocusTime",
    "pomodoroStatus",
    "pomodoroModeLabel",
    "pomodoroTimer",
    "pomodoroProgress",
    "pomodoroStartPauseButton",
    "pomodoroResetButton",
    "pomodoroSkipButton",
    "pomodoroCycleCount",
    "pomodoroFocusMinutes",
    "pomodoroShortBreakMinutes",
    "pomodoroLongBreakMinutes",
    "pomodoroLongBreakEvery",
    "pomodoroApplySettingsButton",
    "pomodoroResetCycleButton",
  ];
  const elements = elementsFor(ids);
  const view = module.createPomodoroView({
    elementById: (id) => elements.get(id),
  });
  view.render({
    config: {
      focusMinutes: 25,
      shortBreakMinutes: 5,
      longBreakMinutes: 15,
      longBreakEvery: 4,
    },
    cycleSummary: "0 lượt",
    durationSeconds: 1500,
    formattedRemaining: "25:00",
    modeLabel: "Tập trung",
    primaryActionLabel: "Bắt đầu",
    remainingSeconds: 1500,
    running: false,
    settingsDisabled: false,
  });
  assert.equal(elements.get("pomodoroTimer").textContent, "25:00");
  assert.equal(elements.get("pomodoroStartPauseButton").textContent, "Bắt đầu");
  view.setStatus("Sẵn sàng.", { storageAvailable: false });
  assert.match(elements.get("pomodoroStatus").textContent, /chỉ còn trong tab/u);

  let toggles = 0;
  const handlers = {
    onApplySettings() {},
    onResetCycle() {},
    onSkip() {},
    onStop() {},
    onToggle() { toggles += 1; },
  };
  assert.equal(view.bind(handlers), true);
  assert.equal(view.bind(handlers), false);
  elements.get("pomodoroStartPauseButton").dispatch("click");
  assert.equal(toggles, 1);
  view.destroy();
  elements.get("pomodoroStartPauseButton").dispatch("click");
  assert.equal(toggles, 1);
});

test("Focus Session view keeps a deterministic empty state and removable selection", async () => {
  const module = await importModuleGraph(
    new URL(
      "../../src/interfaces/static/js/focus-session-view.js",
      import.meta.url,
    ),
  );
  const ids = [
    "focusSessionStatus",
    "focusSessionEmptyState",
    "focusTodoSelect",
    "focusSessionCurrentTarget",
    "focusSessionSummary",
    "focusSessionDailySummary",
    "focusSessionHistory",
  ];
  const elements = elementsFor(ids);
  const view = module.createFocusSessionView({
    documentRef: { createElement: () => new FakeElement() },
    elementById: (id) => elements.get(id),
  });
  view.render({
    activeSession: false,
    currentTarget: "Phần tập trung kế tiếp: Tập trung tự do",
    history: [],
    selectedTodoId: null,
    selectionLocked: false,
    todoIds: new Set(),
    todos: [],
    todosLoaded: true,
    today: { sessions: 0, durationSeconds: 0 },
  });
  assert.equal(elements.get("focusSessionHistory").children.length, 1);
  assert.equal(
    elements.get("focusSessionHistory").children[0].textContent,
    "Chưa có lượt tập trung hoàn thành.",
  );
  assert.match(elements.get("focusSessionSummary").textContent, /0 lượt/u);
  const guided = elements.get("focusSessionEmptyState");
  assert.equal(guided.hidden, false);
  assert.equal(guided.children[0].textContent, "Chưa có phiên tập trung.");
  assert.equal(guided.children.at(-1).textContent, "Chọn việc để tập trung");
  guided.children.at(-1).dispatch("click");
  assert.equal(elements.get("focusTodoSelect").focused, true);

  let changes = 0;
  assert.equal(view.bindSelection(() => { changes += 1; }), true);
  assert.equal(view.bindSelection(() => { changes += 1; }), false);
  elements.get("focusTodoSelect").dispatch("change");
  assert.equal(changes, 1);
  view.destroy();
  elements.get("focusTodoSelect").dispatch("change");
  assert.equal(changes, 1);
});

test("Focus guided empty is hidden before Todo read and for populated history", async () => {
  const module = await importModuleGraph(
    new URL(
      "../../src/interfaces/static/js/focus-session-view.js",
      import.meta.url,
    ),
  );
  const ids = [
    "focusSessionStatus", "focusSessionEmptyState", "focusTodoSelect",
    "focusSessionCurrentTarget", "focusSessionSummary",
    "focusSessionDailySummary", "focusSessionHistory",
  ];
  const elements = elementsFor(ids);
  const view = module.createFocusSessionView({
    documentRef: { createElement: () => new FakeElement() },
    elementById: (id) => elements.get(id),
  });
  const model = {
    activeSession: false,
    currentTarget: "Tập trung tự do",
    history: [],
    selectedTodoId: null,
    selectionLocked: false,
    todoIds: new Set(),
    todos: [],
    todosLoaded: false,
    today: { sessions: 0, durationSeconds: 0 },
  };
  view.render(model);
  assert.equal(elements.get("focusSessionEmptyState").hidden, true);
  view.render({
    ...model,
    history: [{ completedAt: Date.now(), durationSeconds: 60, todoId: null }],
    todosLoaded: true,
  });
  assert.equal(elements.get("focusSessionEmptyState").hidden, true);
});
