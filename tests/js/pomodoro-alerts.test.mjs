import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { moduleGraphDataUrl } from "./helpers/import-module-graph.mjs";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

async function sourceUrl(relativePath) {
  return dataModule(
    await readFile(new URL(relativePath, import.meta.url), "utf8"),
  );
}

const alertStateUrl = await sourceUrl(
  "../../src/interfaces/static/js/pomodoro-alert-state.js",
);
const eventsUrl = await sourceUrl(
  "../../src/interfaces/static/js/pomodoro-events.js",
);
const pomodoroStateUrl = await moduleGraphDataUrl(
  new URL(
    "../../src/interfaces/static/js/pomodoro-state.js",
    import.meta.url,
  ),
);
const uiUrl = await sourceUrl("../../src/interfaces/static/js/ui.js");
const channelsSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/pomodoro-alert-channels.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./pomodoro-state.js"', JSON.stringify(pomodoroStateUrl));
const channelsUrl = dataModule(channelsSource);
const alertsSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/pomodoro-alerts.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./pomodoro-alert-state.js"', JSON.stringify(alertStateUrl))
  .replace(
    '"./pomodoro-alert-channels.js?v=20260805-focus-cycle-2"',
    JSON.stringify(channelsUrl),
  )
  .replace('"./pomodoro-events.js"', JSON.stringify(eventsUrl))
  .replace('"./ui.js"', JSON.stringify(uiUrl));

const alerts = await import(dataModule(alertsSource));
const channels = await import(channelsUrl);
const { POMODORO_EVENTS } = await import(eventsUrl);
const { POMODORO_MODES } = await import(pomodoroStateUrl);

const NOW = Date.parse("2026-07-28T09:25:00+07:00");
const ELEMENT_IDS = [
  "pomodoroPhaseAlert",
  "pomodoroPhaseAlertMessage",
  "pomodoroDismissAlertButton",
  "pomodoroSoundEnabled",
  "pomodoroSoundVolume",
  "pomodoroSoundVolumeValue",
  "pomodoroTestSoundButton",
  "pomodoroNotificationButton",
  "pomodoroNotificationPermissionStatus",
  "pomodoroAlertSettingsStatus",
  "pomodoroStartPauseButton",
  "startDailyFocusButton",
];

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) ?? [];
    callbacks.push(callback);
    this.listeners.set(type, callbacks);
  }

  removeEventListener(type, callback) {
    const callbacks = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      callbacks.filter((candidate) => candidate !== callback),
    );
  }

  dispatch(type) {
    for (const callback of this.listeners.get(type) ?? []) {
      callback({ type, target: this });
    }
  }
}

class FakeElement extends FakeEventTarget {
  constructor() {
    super();
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.textContent = "";
    this.value = "";
  }
}

function completionEvent({
  phaseId = "phase-1",
  completedMode = POMODORO_MODES.focus,
  occurredAt = NOW,
  autoContinues = false,
  reachedAutoRunTarget = false,
} = {}) {
  return {
    type: POMODORO_EVENTS.phaseCompleted,
    occurredAt,
    previous: { phaseId },
    transition: {
      phaseId,
      completedMode,
      autoContinues,
      reachedAutoRunTarget,
    },
  };
}

function fixture({
  permission = "granted",
  notificationSupported = true,
  soundEnabled = true,
  volume = 0.6,
  claimResult = { claimed: true, persisted: true },
  audioPlayResult = { ok: true, reason: "played" },
} = {}) {
  const elements = new Map(
    ELEMENT_IDS.map((id) => [id, new FakeElement()]),
  );
  const documentRef = new FakeEventTarget();
  documentRef.hidden = false;
  const windowRef = new FakeEventTarget();
  const notificationCalls = [];
  let currentPermission = permission;
  const notification = {
    supported: notificationSupported,
    permission: () =>
      notificationSupported ? currentPermission : "unsupported",
    async requestPermission() {
      currentPermission = "granted";
      return currentPermission;
    },
    show(message) {
      notificationCalls.push(message);
    },
  };
  const audioCalls = { unlock: 0, play: [] };
  let audioReady = false;
  const audio = {
    supported: true,
    isReady: () => audioReady,
    async unlock() {
      audioCalls.unlock += 1;
      audioReady = true;
      return { ok: true, reason: "ready" };
    },
    async play(requestedVolume) {
      audioCalls.play.push(requestedVolume);
      return audioPlayResult;
    },
  };
  const claimed = [];
  const saved = [];
  let eventListener = null;
  const controller = alerts.createPomodoroAlertController({
    getElement: (id) => elements.get(id) ?? null,
    subscribeEvents(callback) {
      eventListener = callback;
      return () => {
        eventListener = null;
      };
    },
    loadSettings: () => ({
      version: 1,
      soundEnabled,
      volume,
    }),
    saveSettings(settings) {
      saved.push(settings);
      return { settings, persisted: true };
    },
    claimPhase(phaseId) {
      claimed.push(phaseId);
      return claimResult;
    },
    notification,
    audio,
    documentRef,
    windowRef,
    now: () => NOW,
  });
  return {
    audio,
    audioCalls,
    claimed,
    controller,
    documentRef,
    elements,
    event: (value) => eventListener?.(value),
    notification,
    notificationCalls,
    saved,
    windowRef,
  };
}

async function flushAsyncWork() {
  await new Promise((resolve) => setImmediate(resolve));
}

test("completion always shows an in-page alert and uses generic external alerts", async () => {
  const view = fixture();
  assert.equal(view.controller.initialize(), true);

  view.event(completionEvent());
  await flushAsyncWork();

  assert.equal(view.elements.get("pomodoroPhaseAlert").hidden, false);
  assert.equal(
    view.elements.get("pomodoroPhaseAlertMessage").textContent,
    "Phiên tập trung đã kết thúc. Giờ nghỉ đã sẵn sàng.",
  );
  assert.deepEqual(view.claimed, ["phase-1"]);
  assert.equal(view.notificationCalls.length, 1);
  assert.equal(
    view.notificationCalls[0].includes("Todo"),
    false,
  );
  assert.deepEqual(view.audioCalls.play, [0.6]);
});

test("automatic continuation tells the user the next phase has started", async () => {
  const view = fixture();
  view.controller.initialize();

  view.event(completionEvent({ autoContinues: true }));
  await flushAsyncWork();

  assert.equal(
    view.elements.get("pomodoroPhaseAlertMessage").textContent,
    "Phiên tập trung đã kết thúc. Giờ nghỉ đã tự động bắt đầu.",
  );
  assert.equal(view.notificationCalls[0],
    "Phiên tập trung đã kết thúc. Giờ nghỉ đã tự động bắt đầu.");

  view.event(completionEvent({
    phaseId: "break-1",
    completedMode: POMODORO_MODES.shortBreak,
    autoContinues: true,
  }));
  await flushAsyncWork();
  assert.equal(
    view.elements.get("pomodoroPhaseAlertMessage").textContent,
    "Giờ nghỉ đã kết thúc. Phiên tập trung tiếp theo đã tự động bắt đầu.",
  );
});

test("the final break announces completion of the full Pomodoro chain", async () => {
  const view = fixture();
  view.controller.initialize();

  view.event(completionEvent({
    phaseId: "final-break",
    completedMode: POMODORO_MODES.shortBreak,
    reachedAutoRunTarget: true,
  }));
  await flushAsyncWork();

  assert.equal(
    view.elements.get("pomodoroPhaseAlertMessage").textContent,
    "Giờ nghỉ đã kết thúc. Chuỗi Pomodoro đã hoàn thành.",
  );
  assert.equal(
    view.notificationCalls[0],
    "Giờ nghỉ đã kết thúc. Chuỗi Pomodoro đã hoàn thành.",
  );
});

test("same phase alerts externally once while each tab keeps fallback", async () => {
  const view = fixture();
  view.controller.initialize();
  const event = completionEvent();

  view.event(event);
  view.elements.get("pomodoroPhaseAlert").hidden = true;
  view.event(event);
  await flushAsyncWork();

  assert.equal(view.elements.get("pomodoroPhaseAlert").hidden, false);
  assert.deepEqual(view.claimed, ["phase-1"]);
  assert.equal(view.notificationCalls.length, 1);
  assert.equal(view.audioCalls.play.length, 1);

  view.event(completionEvent({ phaseId: "phase-2" }));
  await flushAsyncWork();
  assert.deepEqual(view.claimed, ["phase-1", "phase-2"]);
  assert.equal(view.notificationCalls.length, 2);
  assert.equal(view.audioCalls.play.length, 2);
});

test("a receipt claimed by another tab suppresses only desktop and sound", async () => {
  const view = fixture({
    claimResult: { claimed: false, persisted: true },
  });
  view.controller.initialize();

  view.event(completionEvent());
  await flushAsyncWork();

  assert.equal(view.elements.get("pomodoroPhaseAlert").hidden, false);
  assert.equal(view.notificationCalls.length, 0);
  assert.equal(view.audioCalls.play.length, 0);
});

test("permission UI distinguishes unsupported, default, denied, and granted", async () => {
  for (const scenario of [
    {
      permission: "default",
      disabled: false,
      text: "chưa được cấp",
    },
    { permission: "denied", disabled: true, text: "bị chặn" },
    { permission: "granted", disabled: true, text: "đã được cấp" },
  ]) {
    const view = fixture({ permission: scenario.permission });
    view.controller.initialize();
    assert.equal(
      view.elements.get("pomodoroNotificationButton").disabled,
      scenario.disabled,
    );
    assert.match(
      view.elements.get("pomodoroNotificationPermissionStatus").textContent,
      new RegExp(scenario.text, "i"),
    );
  }

  const unsupported = fixture({ notificationSupported: false });
  unsupported.controller.initialize();
  assert.equal(
    unsupported.elements.get("pomodoroNotificationButton").disabled,
    true,
  );
  assert.match(
    unsupported.elements.get("pomodoroNotificationPermissionStatus")
      .textContent,
    /không hỗ trợ/i,
  );

  const request = fixture({ permission: "default" });
  request.controller.initialize();
  await request.controller.requestNotificationPermission();
  assert.match(
    request.elements.get("pomodoroNotificationPermissionStatus")
      .textContent,
    /đã được cấp/i,
  );
});

test("notification channel keeps title and body generic", () => {
  const shown = [];
  class FakeNotification {
    static permission = "granted";

    constructor(title, options) {
      shown.push({ title, options });
    }
  }
  const notification =
    channels.createBrowserNotificationAdapter({
      Notification: FakeNotification,
    });
  notification.show("Phiên tập trung đã kết thúc.");

  assert.equal(shown[0].title, "Pomodoro đã hoàn thành");
  assert.equal(
    shown[0].options.body,
    "Phiên tập trung đã kết thúc.",
  );
  assert.equal(shown[0].options.tag, "tro-li-pomodoro-phase");
});

test("start unlocks audio while test sound unlocks and plays current volume", async () => {
  const view = fixture({ volume: 0.75 });
  view.controller.initialize();

  view.elements.get("pomodoroStartPauseButton").dispatch("click");
  await flushAsyncWork();
  assert.equal(view.audioCalls.unlock, 1);
  assert.deepEqual(view.audioCalls.play, []);

  view.elements.get("pomodoroTestSoundButton").dispatch("click");
  await flushAsyncWork();
  assert.equal(view.audioCalls.unlock, 2);
  assert.deepEqual(view.audioCalls.play, [0.75]);
  assert.match(
    view.elements.get("pomodoroAlertSettingsStatus").textContent,
    /đã phát âm thanh thử/i,
  );
});

test("sound toggle and volume are local settings and disabled sound never plays", async () => {
  const view = fixture({ soundEnabled: false });
  view.controller.initialize();
  assert.equal(
    view.elements.get("pomodoroTestSoundButton").disabled,
    true,
  );

  view.event(completionEvent());
  await flushAsyncWork();
  assert.deepEqual(view.audioCalls.play, []);

  const toggle = view.elements.get("pomodoroSoundEnabled");
  toggle.checked = true;
  toggle.dispatch("change");
  const slider = view.elements.get("pomodoroSoundVolume");
  slider.value = "35";
  slider.dispatch("input");
  slider.dispatch("change");

  assert.equal(view.saved.length, 2);
  assert.equal(view.saved[0].soundEnabled, true);
  assert.equal(view.saved[1].volume, 0.35);
  assert.equal(
    view.elements.get("pomodoroSoundVolumeValue").textContent,
    "35%",
  );
});

test("notification and audio failures do not remove the in-page alert", async () => {
  const view = fixture({
    audioPlayResult: { ok: false, reason: "locked" },
  });
  view.notification.show = () => {
    throw new Error("blocked by browser");
  };
  view.controller.initialize();

  view.event(completionEvent());
  await flushAsyncWork();

  assert.equal(view.elements.get("pomodoroPhaseAlert").hidden, false);
  assert.match(
    view.elements.get("pomodoroNotificationPermissionStatus").textContent,
    /notification lỗi/i,
  );
  assert.match(
    view.elements.get("pomodoroAlertSettingsStatus").textContent,
    /chưa được mở khóa/i,
  );
});

test("Web Audio adapter schedules a sustained, bounded two-second chime", async () => {
  const frequencies = [];
  const oscillators = [];
  const envelopes = [];
  const starts = [];
  const stops = [];
  class FakeAudioContext {
    constructor() {
      this.currentTime = 10;
      this.destination = {};
      this.state = "suspended";
    }

    async resume() {
      this.state = "running";
    }

    createOscillator() {
      const oscillator = {
        type: "",
        frequency: {
          setValueAtTime(value) {
            frequencies.push(value);
          },
        },
        connect() {},
        start(value) {
          starts.push(value);
        },
        stop(value) {
          stops.push(value);
        },
      };
      oscillators.push(oscillator);
      return oscillator;
    }

    createGain() {
      const envelope = [];
      envelopes.push(envelope);
      return {
        gain: {
          setValueAtTime(value, at) {
            envelope.push({ method: "set", value, at });
          },
          exponentialRampToValueAtTime(value, at) {
            envelope.push({ method: "ramp", value, at });
          },
        },
        connect() {},
      };
    }
  }

  const audio = channels.createWebAudioAdapter({
    AudioContext: FakeAudioContext,
  });
  assert.equal(audio.supported, true);
  assert.deepEqual(await audio.play(0.6), {
    ok: false,
    reason: "locked",
  });
  assert.deepEqual(await audio.unlock(), { ok: true, reason: "ready" });
  assert.deepEqual(await audio.play(0.6), {
    ok: true,
    reason: "played",
  });
  assert.deepEqual(frequencies, [523.25, 659.25, 783.99]);
  assert.deepEqual(starts, [10, 10.6, 11.2]);
  assert.equal(stops.length, 3);
  const expectedStops = [10.7, 11.3, 12.02];
  for (const [index, actual] of stops.entries()) {
    assert.ok(Math.abs(actual - expectedStops[index]) < 1e-12);
  }
  assert.deepEqual(
    oscillators.map((oscillator) => oscillator.type),
    ["sine", "sine", "sine"],
  );
  assert.equal(stops.at(-1) - starts[0] >= 2, true);
  assert.equal(stops.at(-1) - starts[0] <= 2.1, true);
  assert.equal(envelopes.length, 3);
  for (const envelope of envelopes) {
    assert.deepEqual(
      envelope.map((event) => event.method),
      ["set", "ramp", "ramp", "ramp"],
    );
    assert.equal(envelope[0].value, 0.0001);
    assert.ok(Math.abs(envelope[1].value - 0.24) < 1e-12);
    assert.ok(Math.abs(envelope[2].value - 0.1968) < 1e-12);
    assert.equal(envelope[3].value, 0.0001);
    assert.equal(envelope[2].at > envelope[1].at, true);
    assert.equal(envelope[3].at > envelope[2].at, true);
  }
  const beforeMutedPlay = frequencies.length;
  assert.deepEqual(await audio.play(0), {
    ok: false,
    reason: "muted",
  });
  assert.equal(frequencies.length, beforeMutedPlay);
});

test("Web Audio chime clamps excessive volume to a safe peak", () => {
  const peaks = [];
  const context = {
    currentTime: 0,
    destination: {},
    createOscillator() {
      return {
        type: "",
        frequency: { setValueAtTime() {} },
        connect() {},
        start() {},
        stop() {},
      };
    },
    createGain() {
      let rampIndex = 0;
      return {
        gain: {
          setValueAtTime() {},
          exponentialRampToValueAtTime(value) {
            if (rampIndex === 0) peaks.push(value);
            rampIndex += 1;
          },
        },
        connect() {},
      };
    },
  };

  assert.equal(channels.schedulePomodoroChime(context, 10), true);
  assert.deepEqual(peaks, [0.4, 0.4, 0.4]);
  assert.equal(channels.schedulePomodoroChime(context, 0), false);
});

test("controller initialization fails safely when stale HTML lacks new controls", () => {
  const controller = alerts.createPomodoroAlertController({
    getElement: () => null,
  });
  assert.equal(controller.initialize(), false);
});
