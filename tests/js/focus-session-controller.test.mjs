import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

const CONTROLLER_PATH = new URL(
  "../../src/interfaces/static/js/focus-session.js",
  import.meta.url,
);
const STATE_PATH = new URL(
  "../../src/interfaces/static/js/focus-session-state.js",
  import.meta.url,
);
const LIFECYCLE_PATH = new URL(
  "../../src/interfaces/static/js/focus-session-lifecycle.js",
  import.meta.url,
);
const STORAGE_PATH = new URL(
  "../../src/interfaces/static/js/focus-session-storage.js",
  import.meta.url,
);
const SESSION_EVENTS_PATH = new URL(
  "../../src/interfaces/static/js/focus-session-events.js",
  import.meta.url,
);
const POMODORO_EVENTS_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-events.js",
  import.meta.url,
);
const POMODORO_STATE_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-state.js",
  import.meta.url,
);
const UI_PATH = new URL(
  "../../src/interfaces/static/js/ui.js",
  import.meta.url,
);
const VIEW_PATH = new URL(
  "../../src/interfaces/static/js/focus-session-view.js",
  import.meta.url,
);

const ELEMENT_IDS = [
  "focusSessionStatus",
  "focusSessionEmptyState",
  "focusTodoSelect",
  "focusSessionCurrentTarget",
  "focusSessionSummary",
  "focusSessionDailySummary",
  "focusSessionHistory",
];

let fixtureSequence = 0;

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeElement {
  constructor() {
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
    this.hidden = false;
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, listener) {
    this.listeners.set(
      type,
      (this.listeners.get(type) ?? []).filter((item) => item !== listener),
    );
  }

  listenerCount(type) {
    return (this.listeners.get(type) ?? []).length;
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

  focus() {}
}

class FakeStorage {
  constructor() {
    this.values = new Map();
  }

  getItem(key) {
    return this.values.has(key) ? this.values.get(key) : null;
  }

  setItem(key, value) {
    this.values.set(key, String(value));
  }
}

function focusSnapshot({
  autoRunTodoId,
  autoRunId = "daily-run-controller-1",
  autoRun = true,
  mode,
  phaseId = null,
  startedAt = null,
}) {
  return {
    mode,
    phaseId,
    phaseStartedAt: startedAt,
    config: { focusMinutes: 1 },
    autoRun: autoRun
      ? { runId: autoRunId, todoId: autoRunTodoId }
      : null,
  };
}

async function createFixture() {
  const originalDateNow = Date.now;
  const originalDocument = globalThis.document;
  const originalLocalStorage = globalThis.localStorage;
  const originalWindow = globalThis.window;
  const clock = { now: Date.parse("2026-08-05T09:00:00+07:00") };
  const storage = new FakeStorage();
  const elements = new Map(
    ELEMENT_IDS.map((id) => [id, new FakeElement()]),
  );
  const documentRef = {
    createElement() {
      return new FakeElement();
    },
    getElementById(id) {
      return elements.get(id) ?? null;
    },
  };
  const windowListeners = new Map();
  const windowRef = {
    addEventListener(type, listener) {
      const listeners = windowListeners.get(type) ?? [];
      listeners.push(listener);
      windowListeners.set(type, listeners);
    },
    removeEventListener(type, listener) {
      windowListeners.set(
        type,
        (windowListeners.get(type) ?? []).filter((item) => item !== listener),
      );
    },
    listenerCount(type) {
      return (windowListeners.get(type) ?? []).length;
    },
  };

  Date.now = () => clock.now;
  globalThis.document = documentRef;
  globalThis.localStorage = storage;
  globalThis.window = windowRef;

  const token = `focus-controller-${fixtureSequence += 1}`;
  const stateUrl = await moduleGraphDataUrl(STATE_PATH);
  const pomodoroStateUrl = await moduleGraphDataUrl(POMODORO_STATE_PATH);
  const pomodoroEventsUrl = dataModule(
    `${await readFile(POMODORO_EVENTS_PATH, "utf8")}\n// ${token}`,
  );
  const lifecycleSource = (
    `${await readFile(LIFECYCLE_PATH, "utf8")}\n// ${token}`
  )
    .replace("\"./focus-session-state.js\"", JSON.stringify(stateUrl))
    .replace(
      "\"./pomodoro-events.js\"",
      JSON.stringify(pomodoroEventsUrl),
    )
    .replace(
      "\"./pomodoro-state.js\"",
      JSON.stringify(pomodoroStateUrl),
    );
  const lifecycleUrl = dataModule(lifecycleSource);
  const storageUrl = await moduleGraphDataUrl(STORAGE_PATH);
  const sessionEventsUrl = dataModule(
    `${await readFile(SESSION_EVENTS_PATH, "utf8")}\n// ${token}`,
  );
  const uiUrl = dataModule(
    `${await readFile(UI_PATH, "utf8")}\n// ${token}`,
  );
  const viewUrl = dataModule(
    `${await readFile(VIEW_PATH, "utf8")}\n// ${token}`.replace(
      '"./ui.js"',
      JSON.stringify(uiUrl),
    ),
  );
  const controllerSource = (
    `${await readFile(CONTROLLER_PATH, "utf8")}\n// ${token}`
  )
    .replace("\"./focus-session-state.js\"", JSON.stringify(stateUrl))
    .replace(
      "\"./focus-session-lifecycle.js\"",
      JSON.stringify(lifecycleUrl),
    )
    .replace("\"./focus-session-storage.js\"", JSON.stringify(storageUrl))
    .replace(
      "\"./focus-session-events.js\"",
      JSON.stringify(sessionEventsUrl),
    )
    .replace(
      "\"./pomodoro-events.js\"",
      JSON.stringify(pomodoroEventsUrl),
    )
    .replace("\"./focus-session-view.js\"", JSON.stringify(viewUrl))
    .replace("\"./ui.js\"", JSON.stringify(uiUrl));

  const state = await import(stateUrl);
  const pomodoroState = await import(pomodoroStateUrl);
  const pomodoroEvents = await import(pomodoroEventsUrl);
  const sessionEvents = await import(sessionEventsUrl);
  const completions = [];
  const unsubscribe = sessionEvents.subscribeFocusSessionCompletions(
    (event) => completions.push(event),
  );
  const controller = await import(dataModule(controllerSource));
  controller.initializeFocusSession({ isAutoRunActive: () => true });

  function publishAutoRunFocusStart(todoId, phaseId) {
    const current = focusSnapshot({
      autoRunTodoId: todoId,
      mode: pomodoroState.POMODORO_MODES.focus,
      phaseId,
      startedAt: clock.now,
    });
    pomodoroEvents.publishPomodoroEvent({
      type: pomodoroEvents.POMODORO_EVENTS.phaseStarted,
      cause: "automation",
      occurredAt: clock.now,
      persisted: true,
      current,
      transition: {
        phaseId,
        phaseStartedAt: clock.now,
        plannedSeconds: 60,
      },
    });
    return current;
  }

  function publishAutomationEnded(todoId) {
    pomodoroEvents.publishPomodoroEvent({
      type: pomodoroEvents.POMODORO_EVENTS.phaseCompleted,
      cause: "timer",
      occurredAt: clock.now,
      persisted: true,
      previous: focusSnapshot({
        autoRunTodoId: todoId,
        mode: pomodoroState.POMODORO_MODES.shortBreak,
      }),
      current: focusSnapshot({
        autoRunTodoId: null,
        autoRun: false,
        mode: pomodoroState.POMODORO_MODES.focus,
      }),
      transition: {
        completedMode: pomodoroState.POMODORO_MODES.shortBreak,
        nextMode: pomodoroState.POMODORO_MODES.focus,
      },
    });
  }

  function publishAutoRunFocusCompletion(todoId, phaseId, previous) {
    clock.now += 60_000;
    pomodoroEvents.publishPomodoroEvent({
      type: pomodoroEvents.POMODORO_EVENTS.phaseCompleted,
      cause: "timer",
      occurredAt: clock.now,
      persisted: true,
      previous,
      current: focusSnapshot({
        autoRunTodoId: todoId,
        mode: pomodoroState.POMODORO_MODES.shortBreak,
      }),
      transition: {
        completedMode: pomodoroState.POMODORO_MODES.focus,
        nextMode: pomodoroState.POMODORO_MODES.shortBreak,
        phaseId,
        phaseStartedAt: previous.phaseStartedAt,
        plannedSeconds: 60,
        autoContinues: true,
      },
    });
  }

  return {
    completions,
    controller,
    elements,
    publishAutoRunFocusCompletion,
    publishAutoRunFocusStart,
    publishAutomationEnded,
    readStoredState() {
      const value = storage.getItem(state.FOCUS_SESSION_STORAGE_KEY);
      assert.notEqual(value, null);
      return JSON.parse(value);
    },
    restore() {
      unsubscribe();
      Date.now = originalDateNow;
      globalThis.document = originalDocument;
      globalThis.localStorage = originalLocalStorage;
      globalThis.window = originalWindow;
    },
    windowRef,
  };
}

test("auto-run before Todo options load preserves and credits its Todo identity", async () => {
  const view = await createFixture();
  try {
    const phaseId = "auto-before-todos-focus-1";
    const previous = view.publishAutoRunFocusStart(7, phaseId);

    let stored = view.readStoredState();
    assert.equal(stored.selectedTodoId, 7);
    assert.equal(stored.activeSession.id, phaseId);
    assert.equal(
      stored.activeSession.automationRunId,
      "daily-run-controller-1",
    );
    assert.equal(stored.activeSession.todoId, 7);
    assert.equal(stored.activeSession.todoTitle, null);

    view.publishAutoRunFocusCompletion(7, phaseId, previous);

    assert.equal(view.completions.length, 1);
    assert.equal(view.completions[0].record.id, phaseId);
    assert.equal(
      view.completions[0].record.automationRunId,
      "daily-run-controller-1",
    );
    assert.equal(view.completions[0].record.todoId, 7);
    assert.equal(view.completions[0].record.todoTitle, null);
    stored = view.readStoredState();
    assert.equal(stored.activeSession, null);
    assert.equal(stored.history[0].todoId, 7);
    assert.equal(
      stored.history[0].automationRunId,
      "daily-run-controller-1",
    );

    view.publishAutomationEnded(7);
    stored = view.readStoredState();
    assert.equal(stored.selectedTodoId, null);
  } finally {
    view.restore();
  }
});

test("loaded Todo options fail closed when the auto-run Todo is absent", async () => {
  const view = await createFixture();
  try {
    view.controller.updateFocusTodoOptions([{ id: 8, title: "Todo khác" }]);
    const phaseId = "auto-missing-todo-focus-1";
    const previous = view.publishAutoRunFocusStart(7, phaseId);

    let stored = view.readStoredState();
    assert.equal(stored.selectedTodoId, null);
    assert.equal(stored.activeSession.id, phaseId);
    assert.equal(stored.activeSession.todoId, null);

    view.publishAutoRunFocusCompletion(7, phaseId, previous);

    assert.equal(view.completions.length, 1);
    assert.equal(view.completions[0].record.todoId, null);
    stored = view.readStoredState();
    assert.equal(stored.history[0].todoId, null);
  } finally {
    view.restore();
  }
});

test("destroy removes selection and cross-tab listeners before remount", async () => {
  const view = await createFixture();
  try {
    assert.equal(view.elements.get("focusTodoSelect").listenerCount("change"), 1);
    assert.equal(view.windowRef.listenerCount("storage"), 1);
    assert.equal(view.controller.initializeFocusSession(), false);

    assert.equal(view.controller.destroyFocusSession(), true);
    assert.equal(view.controller.destroyFocusSession(), false);
    assert.equal(view.elements.get("focusTodoSelect").listenerCount("change"), 0);
    assert.equal(view.windowRef.listenerCount("storage"), 0);

    assert.equal(view.controller.initializeFocusSession(), true);
    assert.equal(view.elements.get("focusTodoSelect").listenerCount("change"), 1);
    assert.equal(view.windowRef.listenerCount("storage"), 1);
  } finally {
    view.controller.destroyFocusSession();
    view.restore();
  }
});
