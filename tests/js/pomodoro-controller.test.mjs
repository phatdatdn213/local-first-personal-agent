import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

const CONTROLLER_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro.js",
  import.meta.url,
);
const STATE_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-state.js",
  import.meta.url,
);
const STORAGE_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-storage.js",
  import.meta.url,
);
const EVENTS_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-events.js",
  import.meta.url,
);
const UI_PATH = new URL(
  "../../src/interfaces/static/js/ui.js",
  import.meta.url,
);
const VIEW_PATH = new URL(
  "../../src/interfaces/static/js/pomodoro-view.js",
  import.meta.url,
);

const ELEMENT_IDS = [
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

const ONE_MINUTE_CONFIG = Object.freeze({
  focusMinutes: 1,
  shortBreakMinutes: 1,
  longBreakMinutes: 1,
  longBreakEvery: 4,
});

let fixtureSequence = 0;

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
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

  dispatch(type, details = {}) {
    for (const listener of this.listeners.get(type) ?? []) {
      listener({ type, target: this, ...details });
    }
  }
}

class FakeElement extends FakeEventTarget {
  constructor() {
    super();
    this.dataset = {};
    this.dateTime = "";
    this.disabled = false;
    this.hidden = false;
    this.max = 0;
    this.textContent = "";
    this.value = "";
  }

  click() {
    this.dispatch("click");
  }
}

class FakeStorage {
  constructor() {
    this.values = new Map();
  }

  getItem(key) {
    return this.values.has(key) ? this.values.get(key) : null;
  }

  removeItem(key) {
    this.values.delete(key);
  }

  setItem(key, value) {
    this.values.set(key, String(value));
  }
}

async function createFixture({
  now = Date.parse("2026-08-05T09:00:00+07:00"),
  initialState = null,
} = {}) {
  const originalDateNow = Date.now;
  const originalDocument = globalThis.document;
  const originalLocalStorage = globalThis.localStorage;
  const originalWindow = globalThis.window;
  const clock = { now };
  const elements = new Map(
    ELEMENT_IDS.map((id) => [id, new FakeElement()]),
  );
  const documentRef = new FakeEventTarget();
  documentRef.hidden = false;
  documentRef.getElementById = (id) => elements.get(id) ?? null;
  const intervalCallbacks = [];
  const windowRef = new FakeEventTarget();
  windowRef.setInterval = (callback) => {
    intervalCallbacks.push({ active: true, callback });
    return intervalCallbacks.length;
  };
  windowRef.clearInterval = (intervalId) => {
    const interval = intervalCallbacks[intervalId - 1];
    if (interval) interval.active = false;
  };
  const storage = new FakeStorage();

  Date.now = () => clock.now;
  globalThis.document = documentRef;
  globalThis.localStorage = storage;
  globalThis.window = windowRef;

  const token = `fixture-${fixtureSequence += 1}`;
  const stateUrl = await moduleGraphDataUrl(STATE_PATH);
  const eventsSource = `${await readFile(EVENTS_PATH, "utf8")}\n// ${token}`;
  const eventsUrl = dataModule(eventsSource);
  const uiSource = `${await readFile(UI_PATH, "utf8")}\n// ${token}`;
  const uiUrl = dataModule(uiSource);
  const viewUrl = dataModule(
    `${await readFile(VIEW_PATH, "utf8")}\n// ${token}`.replace(
      '"./ui.js"',
      JSON.stringify(uiUrl),
    ),
  );
  const storageUrl = await moduleGraphDataUrl(STORAGE_PATH);
  const state = await import(stateUrl);

  if (initialState !== null) {
    const value =
      typeof initialState === "function"
        ? initialState(state, clock.now)
        : initialState;
    storage.setItem(state.POMODORO_STORAGE_KEY, JSON.stringify(value));
  }

  const controllerSource = (
    `${await readFile(CONTROLLER_PATH, "utf8")}\n// ${token}`
  )
    .replace('"./pomodoro-state.js"', JSON.stringify(stateUrl))
    .replace('"./pomodoro-storage.js"', JSON.stringify(storageUrl))
    .replace('"./pomodoro-events.js"', JSON.stringify(eventsUrl))
    .replace('"./pomodoro-view.js"', JSON.stringify(viewUrl))
    .replace('"./ui.js"', JSON.stringify(uiUrl));
  const eventsModule = await import(eventsUrl);
  const capturedEvents = [];
  const unsubscribe = eventsModule.subscribePomodoroEvents((event) => {
    capturedEvents.push(event);
  });
  const controller = await import(dataModule(controllerSource));

  return {
    capturedEvents,
    clock,
    controller,
    elements,
    events: eventsModule.POMODORO_EVENTS,
    initialize() {
      return controller.initializePomodoro();
    },
    activeIntervalCount() {
      return intervalCallbacks.filter((interval) => interval.active).length;
    },
    readStoredState() {
      const value = storage.getItem(state.POMODORO_STORAGE_KEY);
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
    state,
    tick() {
      for (const interval of intervalCallbacks) {
        if (interval.active) interval.callback();
      }
    },
    windowRef,
  };
}

function startThreeFocusRun(view) {
  return view.controller.startFocusPomodoro({
    autoRunFocusSessions: 3,
    autoRunTodoId: 7,
    autoRunId: "daily-plan-3-focus",
  });
}

function advanceOnePhase(view) {
  view.clock.now += 60 * 1000;
  view.tick();
}

test("the dashboard clock follows the same countdown, pause and break as the Focus panel", async () => {
  const view = await createFixture({
    initialState: (state, now) => state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    view.initialize();
    const badge = view.elements.get("dashboardFocusClock");
    const phase = view.elements.get("dashboardFocusPhase");
    const time = view.elements.get("dashboardFocusTime");
    const panelTime = view.elements.get("pomodoroTimer");
    const toggle = view.elements.get("pomodoroStartPauseButton");
    assert.equal(time.textContent, "01:00");
    assert.equal(badge.dataset.running, "false");
    toggle.click();
    view.clock.now += 5_000;
    view.tick();
    assert.equal(time.textContent, "00:55");
    assert.equal(time.textContent, panelTime.textContent);
    assert.equal(time.dateTime, panelTime.dateTime);
    assert.equal(badge.dataset.running, "true");

    toggle.click();
    view.clock.now += 15_000;
    view.tick();
    assert.equal(time.textContent, "00:55");
    assert.equal(badge.dataset.running, "false");

    toggle.click();
    view.clock.now += 55_000;
    view.tick();
    assert.equal(phase.textContent, "Nghỉ ngắn");
    assert.equal(time.textContent, "01:00");
    assert.equal(view.activeIntervalCount(), 1);
  } finally {
    view.restore();
  }
});

test("Todo completion during break stops only after the full session", async () => {
  const view = await createFixture({
    initialState: (state, now) =>
      state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    view.initialize();
    startThreeFocusRun(view);
    advanceOnePhase(view);
    let stored = view.readStoredState();
    assert.equal(stored.mode, view.state.POMODORO_MODES.shortBreak);
    assert.equal(stored.autoRun.awaitingBreak, true);

    const handled = view.controller.cancelPomodoroAutoRunForTodo(7);
    assert.equal(handled, true);
    stored = view.readStoredState();
    assert.notEqual(stored.autoRun, null);
    assert.equal(stored.autoRun.stopAfterFocusCount, 1);
    assert.match(
      view.elements.get("pomodoroStatus").textContent,
      /dừng sau giờ nghỉ hiện tại/u,
    );
    assert.equal(
      view.capturedEvents.some(
        (event) => event.type === view.events.automationCancelled,
      ),
      false,
    );

    advanceOnePhase(view);
    stored = view.readStoredState();
    assert.equal(stored.autoRun, null);
    assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
    assert.equal(
      view.capturedEvents.at(-1).transition.completedMode,
      view.state.POMODORO_MODES.shortBreak,
    );
  } finally {
    view.restore();
  }
});

test("auto-run completes three full focus-break sessions before stopping", async () => {
  const view = await createFixture({
    initialState: (state, now) =>
      state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    view.initialize();
    view.capturedEvents.length = 0;

    assert.deepEqual(startThreeFocusRun(view), {
      started: true,
      reason: "started",
    });
    assert.equal(view.controller.isPomodoroAutoRunActive(), true);

    advanceOnePhase(view);
    assert.deepEqual(
      view.capturedEvents.slice(1, 3).map((event) => [
        event.type,
        event.cause,
        event.current.mode,
      ]),
      [
        [view.events.phaseCompleted, "timer", view.state.POMODORO_MODES.shortBreak],
        [view.events.phaseStarted, "automation", view.state.POMODORO_MODES.shortBreak],
      ],
    );
    assert.equal(view.capturedEvents[1].transition.autoContinues, true);

    advanceOnePhase(view);
    assert.deepEqual(
      view.capturedEvents.slice(3, 5).map((event) => [
        event.type,
        event.cause,
        event.current.mode,
      ]),
      [
        [view.events.phaseCompleted, "timer", view.state.POMODORO_MODES.focus],
        [view.events.phaseStarted, "automation", view.state.POMODORO_MODES.focus],
      ],
    );

    advanceOnePhase(view);
    advanceOnePhase(view);
    advanceOnePhase(view);

    let stored = view.readStoredState();
    assert.equal(stored.completedFocusSessions, 3);
    assert.equal(stored.mode, view.state.POMODORO_MODES.shortBreak);
    assert.equal(stored.running, true);
    assert.notEqual(stored.autoRun, null);
    assert.equal(view.controller.isPomodoroAutoRunActive(), true);

    advanceOnePhase(view);

    stored = view.readStoredState();
    assert.equal(stored.completedFocusSessions, 3);
    assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
    assert.equal(stored.running, false);
    assert.equal(stored.autoRun, null);
    assert.equal(view.controller.isPomodoroAutoRunActive(), false);

    const completed = view.capturedEvents.filter(
      (event) => event.type === view.events.phaseCompleted,
    );
    const automaticallyStarted = view.capturedEvents.filter(
      (event) =>
        event.type === view.events.phaseStarted &&
        event.cause === "automation",
    );
    assert.deepEqual(
      completed.map((event) => event.transition.completedMode),
      [
        view.state.POMODORO_MODES.focus,
        view.state.POMODORO_MODES.shortBreak,
        view.state.POMODORO_MODES.focus,
        view.state.POMODORO_MODES.shortBreak,
        view.state.POMODORO_MODES.focus,
        view.state.POMODORO_MODES.shortBreak,
      ],
    );
    assert.equal(automaticallyStarted.length, 5);
    assert.equal(completed.at(-1).transition.reachedAutoRunTarget, true);
    assert.equal(completed.at(-1).transition.autoContinues, false);
    assert.equal(view.capturedEvents.at(-1).type, view.events.phaseCompleted);
  } finally {
    view.restore();
  }
});

test("a four-session chain completes its final long break before stopping", async () => {
  const view = await createFixture({
    initialState: (state, now) =>
      state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    view.initialize();
    view.controller.startFocusPomodoro({
      autoRunFocusSessions: 4,
      autoRunTodoId: 7,
      autoRunId: "daily-plan-4-sessions",
    });

    for (let phase = 0; phase < 7; phase += 1) {
      advanceOnePhase(view);
    }
    let stored = view.readStoredState();
    assert.equal(stored.completedFocusSessions, 4);
    assert.equal(stored.mode, view.state.POMODORO_MODES.longBreak);
    assert.equal(stored.running, true);
    assert.equal(stored.autoRun.awaitingBreak, true);

    advanceOnePhase(view);
    stored = view.readStoredState();
    assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
    assert.equal(stored.running, false);
    assert.equal(stored.autoRun, null);
    assert.equal(
      view.capturedEvents.at(-1).transition.completedMode,
      view.state.POMODORO_MODES.longBreak,
    );
    assert.equal(
      view.capturedEvents.at(-1).transition.reachedAutoRunTarget,
      true,
    );
  } finally {
    view.restore();
  }
});

test("reload completes an overdue final break without starting another focus", async () => {
  const view = await createFixture({
    now: Date.parse("2026-08-05T10:00:00+07:00"),
    initialState: (state, now) => {
      const startedAt = now - 2 * 60 * 1000;
      const fresh = {
        ...state.createPomodoroState(ONE_MINUTE_CONFIG, startedAt),
        completedFocusSessions: 3,
      };
      const armed = state.armPomodoroAutoRun(
        fresh,
        { runId: "overdue-final-break", todoId: 7, focusSessions: 1 },
        startedAt,
      );
      const readyFinalBreak = state.completePomodoroPhase(
        armed,
        startedAt,
      ).state;
      return state.startPomodoro(
        readyFinalBreak,
        startedAt,
        "overdue-final-long-break",
      );
    },
  });
  try {
    view.initialize();

    const completed = view.capturedEvents.filter(
      (event) => event.type === view.events.phaseCompleted,
    );
    const started = view.capturedEvents.filter(
      (event) => event.type === view.events.phaseStarted,
    );
    assert.equal(completed.length, 1);
    assert.equal(completed[0].cause, "reload");
    assert.equal(
      completed[0].transition.completedMode,
      view.state.POMODORO_MODES.longBreak,
    );
    assert.equal(completed[0].transition.reachedAutoRunTarget, true);
    assert.equal(started.length, 0);

    const stored = view.readStoredState();
    assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
    assert.equal(stored.running, false);
    assert.equal(stored.autoRun, null);
  } finally {
    view.restore();
  }
});

test("pausing suspends the chain until the user explicitly resumes it", async () => {
  const view = await createFixture({
    initialState: (state, now) =>
      state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    view.initialize();
    view.capturedEvents.length = 0;
    startThreeFocusRun(view);

    view.clock.now += 10 * 1000;
    view.elements.get("pomodoroStartPauseButton").click();
    const pausedEventCount = view.capturedEvents.length;
    let stored = view.readStoredState();
    assert.equal(stored.running, false);
    assert.equal(stored.autoRun.suspended, true);
    assert.equal(stored.remainingSeconds, 50);

    view.clock.now += 5 * 60 * 1000;
    view.tick();
    stored = view.readStoredState();
    assert.equal(view.capturedEvents.length, pausedEventCount);
    assert.equal(stored.running, false);
    assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
    assert.equal(stored.completedFocusSessions, 0);
    assert.equal(stored.autoRun.suspended, true);

    view.elements.get("pomodoroStartPauseButton").click();
    stored = view.readStoredState();
    assert.equal(stored.running, true);
    assert.equal(stored.autoRun.suspended, false);
    assert.equal(view.capturedEvents.at(-1).type, view.events.phaseStarted);
    assert.equal(view.capturedEvents.at(-1).cause, "user");
  } finally {
    view.restore();
  }
});

test("one click arms the chain from a ready or running break", async (t) => {
  await t.test("ready break", async () => {
    const view = await createFixture({
      initialState: (state, now) =>
        state.completePomodoroPhase(
          state.createPomodoroState(ONE_MINUTE_CONFIG, now),
          now,
        ).state,
    });
    try {
      view.initialize();
      assert.deepEqual(startThreeFocusRun(view), {
        started: true,
        reason: "started",
      });
      let stored = view.readStoredState();
      assert.equal(stored.mode, view.state.POMODORO_MODES.shortBreak);
      assert.equal(stored.running, true);
      assert.equal(stored.autoRun.stopAfterFocusCount, 4);

      advanceOnePhase(view);
      stored = view.readStoredState();
      assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
      assert.equal(stored.running, true);
      assert.equal(stored.autoRun.stopAfterFocusCount, 4);
    } finally {
      view.restore();
    }
  });

  await t.test("running break", async () => {
    const view = await createFixture({
      initialState: (state, now) => {
        const readyBreak = state.completePomodoroPhase(
          state.createPomodoroState(ONE_MINUTE_CONFIG, now),
          now,
        ).state;
        return state.startPomodoro(readyBreak, now, "manual-break");
      },
    });
    try {
      view.initialize();
      view.capturedEvents.length = 0;
      assert.deepEqual(startThreeFocusRun(view), {
        started: true,
        reason: "started",
      });
      const stored = view.readStoredState();
      assert.equal(stored.phaseId, "manual-break");
      assert.equal(stored.running, true);
      assert.equal(stored.autoRun.stopAfterFocusCount, 4);
      assert.equal(
        view.capturedEvents.at(-1).type,
        view.events.automationArmed,
      );
    } finally {
      view.restore();
    }
  });
});

test("reset, skip, and a local day boundary each cancel auto-run", async (t) => {
  await t.test("reset", async () => {
    const view = await createFixture({
      initialState: (state, now) =>
        state.createPomodoroState(ONE_MINUTE_CONFIG, now),
    });
    try {
      view.initialize();
      startThreeFocusRun(view);
      view.elements.get("pomodoroResetButton").click();

      const stored = view.readStoredState();
      assert.equal(stored.autoRun, null);
      assert.equal(stored.running, false);
      assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
      assert.equal(stored.completedFocusSessions, 0);
      assert.equal(view.capturedEvents.at(-1).type, view.events.cycleReset);
    } finally {
      view.restore();
    }
  });

  await t.test("skip", async () => {
    const view = await createFixture({
      initialState: (state, now) =>
        state.createPomodoroState(ONE_MINUTE_CONFIG, now),
    });
    try {
      view.initialize();
      startThreeFocusRun(view);
      view.elements.get("pomodoroSkipButton").click();

      const stored = view.readStoredState();
      assert.equal(stored.autoRun, null);
      assert.equal(stored.running, false);
      assert.equal(stored.mode, view.state.POMODORO_MODES.shortBreak);
      assert.equal(stored.completedFocusSessions, 0);
      assert.equal(view.capturedEvents.at(-1).type, view.events.phaseSkipped);
    } finally {
      view.restore();
    }
  });

  await t.test("day boundary", async () => {
    const view = await createFixture({
      now: Date.parse("2026-08-05T23:59:50+07:00"),
      initialState: (state, now) =>
        state.createPomodoroState(ONE_MINUTE_CONFIG, now),
    });
    try {
      view.initialize();
      startThreeFocusRun(view);
      view.capturedEvents.length = 0;
      view.clock.now += 20 * 1000;
      view.tick();

      const stored = view.readStoredState();
      assert.equal(stored.autoRun, null);
      assert.equal(stored.running, false);
      assert.equal(stored.mode, view.state.POMODORO_MODES.focus);
      assert.equal(stored.completedFocusSessions, 0);
      assert.equal(
        stored.cycleDate,
        view.state.pomodoroLocalDateKey(view.clock.now),
      );
      assert.deepEqual(
        view.capturedEvents.map((event) => [event.type, event.cause]),
        [[view.events.cycleReset, "day_boundary"]],
      );
    } finally {
      view.restore();
    }
  });
});

test("reload of a long-expired auto-run completes only one phase", async () => {
  const view = await createFixture({
    now: Date.parse("2026-08-05T10:00:00+07:00"),
    initialState: (state, now) => {
      const startedAt = now - 10 * 60 * 1000;
      const fresh = state.createPomodoroState(
        ONE_MINUTE_CONFIG,
        startedAt,
      );
      const armed = state.armPomodoroAutoRun(
        fresh,
        { runId: "overdue-run", todoId: 7, focusSessions: 3 },
        startedAt,
      );
      return state.startPomodoro(armed, startedAt, "overdue-focus");
    },
  });
  try {
    view.initialize();

    const completed = view.capturedEvents.filter(
      (event) => event.type === view.events.phaseCompleted,
    );
    const started = view.capturedEvents.filter(
      (event) => event.type === view.events.phaseStarted,
    );
    assert.equal(completed.length, 1);
    assert.equal(completed[0].cause, "reload");
    assert.equal(completed[0].transition.completedMode, view.state.POMODORO_MODES.focus);
    assert.equal(started.length, 1);
    assert.equal(started[0].cause, "automation");
    assert.equal(started[0].current.mode, view.state.POMODORO_MODES.shortBreak);

    const stored = view.readStoredState();
    assert.equal(stored.completedFocusSessions, 1);
    assert.equal(stored.mode, view.state.POMODORO_MODES.shortBreak);
    assert.equal(stored.running, true);
    assert.equal(stored.endsAt, view.clock.now + 60 * 1000);
    assert.equal(stored.autoRun.stopAfterFocusCount, 3);
  } finally {
    view.restore();
  }
});

test("destroy removes the timer and listeners before a clean remount", async () => {
  const view = await createFixture({
    initialState: (state, now) =>
      state.createPomodoroState(ONE_MINUTE_CONFIG, now),
  });
  try {
    assert.equal(view.initialize(), true);
    assert.equal(view.initialize(), false);
    assert.equal(view.activeIntervalCount(), 1);
    assert.equal(
      view.elements.get("pomodoroStartPauseButton").listenerCount("click"),
      1,
    );
    assert.equal(view.windowRef.listenerCount("storage"), 1);

    assert.equal(view.controller.destroyPomodoro(), true);
    assert.equal(view.controller.destroyPomodoro(), false);
    assert.equal(view.activeIntervalCount(), 0);
    assert.equal(
      view.elements.get("pomodoroStartPauseButton").listenerCount("click"),
      0,
    );
    assert.equal(view.windowRef.listenerCount("storage"), 0);

    assert.equal(view.initialize(), true);
    assert.equal(view.activeIntervalCount(), 1);
    assert.equal(
      view.elements.get("pomodoroStartPauseButton").listenerCount("click"),
      1,
    );
  } finally {
    view.controller.destroyPomodoro();
    view.restore();
  }
});
