import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

async function moduleSource(path) {
  return readFile(new URL(path, import.meta.url), "utf8");
}

const stateUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/speech-output-state.js",
  ),
);
const adapterUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/speech-synthesis-adapter.js",
  ),
);
const controllerSource = (
  await moduleSource("../../src/interfaces/static/js/speech-output.js")
)
  .replace('"./speech-output-state.js"', JSON.stringify(stateUrl))
  .replace('"./speech-synthesis-adapter.js"', JSON.stringify(adapterUrl));
const speechOutput = await import(dataModule(controllerSource));

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(callback);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, callback) {
    const listeners = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      listeners.filter((candidate) => candidate !== callback),
    );
  }

  dispatchEvent(event) {
    event.target ??= this;
    for (const callback of [...(this.listeners.get(event.type) ?? [])]) {
      callback(event);
    }
    return true;
  }
}

class FakeNode extends FakeEventTarget {
  constructor({ checked = false, value = "" } = {}) {
    super();
    this.checked = checked;
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.textContent = "";
    this.value = value;
  }
}

class FakeDocument extends FakeEventTarget {
  constructor() {
    super();
    this.hidden = false;
    this.nodes = new Map([
      ["autoReadChatResponse", new FakeNode()],
      ["speechInputLanguage", new FakeNode({ value: "vi-VN" })],
      ["speechOutputLanguage", new FakeNode({ value: "input" })],
      ["speechOutputRate", new FakeNode({ value: "1" })],
      ["readChatResponseButton", new FakeNode()],
      ["speechOutputStatus", new FakeNode()],
      ["stopSpeechOutputButton", new FakeNode()],
      ["chatPlayback", new FakeNode()],
      ["chatListenButton", new FakeNode()],
      ["chatStopListeningButton", new FakeNode()],
      ["chatPlaybackStatus", new FakeNode()],
    ]);
  }

  getElementById(id) {
    return this.nodes.get(id) ?? null;
  }
}

class FakeTimer {
  constructor() {
    this.nextId = 1;
    this.now = 0;
    this.timers = new Map();
  }

  clearTimeout(id) {
    this.timers.delete(id);
  }

  setTimeout(callback, delay = 0) {
    const id = this.nextId;
    this.nextId += 1;
    this.timers.set(id, {
      callback,
      dueAt: this.now + Math.max(0, Number(delay) || 0),
    });
    return id;
  }

  advance(milliseconds) {
    const target = this.now + milliseconds;
    for (const [id, timer] of [...this.timers.entries()]) {
      if (timer.dueAt > target) continue;
      this.timers.delete(id);
      this.now = timer.dueAt;
      timer.callback();
    }
    this.now = target;
  }
}

function createAdapter({ supported = true, voices = ["vi-VN", "en-US"] } = {}) {
  const calls = [];
  const localLanguages = new Set(voices);
  let cancelCount = 0;
  let unsubscribeCount = 0;
  let voicesChanged = () => {};
  const adapter = {
    supported,
    cancel() {
      cancelCount += 1;
      return true;
    },
    hasLocalVoice(language) {
      return localLanguages.has(language);
    },
    speak(options) {
      calls.push(options);
      return Object.freeze({ started: true });
    },
    subscribeVoicesChanged(listener) {
      voicesChanged = listener;
      return () => {
        unsubscribeCount += 1;
      };
    },
  };
  return {
    adapter,
    calls,
    cancelCount: () => cancelCount,
    emitVoicesChanged: () => voicesChanged(),
    localLanguages,
    unsubscribeCount: () => unsubscribeCount,
  };
}

function fixture({
  adapterOptions,
  controllerOptions = {},
  onBeforeStart = () => {},
} = {}) {
  const documentRef = new FakeDocument();
  const windowRef = new FakeEventTarget();
  const created = createAdapter(adapterOptions);
  const timer = new FakeTimer();
  const controller = speechOutput.createSpeechOutputController({
    adapter: created.adapter,
    clearTimeoutFn: timer.clearTimeout.bind(timer),
    documentRef,
    onBeforeStart,
    setTimeoutFn: timer.setTimeout.bind(timer),
    windowRef,
    ...controllerOptions,
  });
  return {
    ...created,
    auto: documentRef.getElementById("autoReadChatResponse"),
    controller,
    documentRef,
    inputLanguage: documentRef.getElementById("speechInputLanguage"),
    language: documentRef.getElementById("speechOutputLanguage"),
    rate: documentRef.getElementById("speechOutputRate"),
    read: documentRef.getElementById("readChatResponseButton"),
    status: documentRef.getElementById("speechOutputStatus"),
    stop: documentRef.getElementById("stopSpeechOutputButton"),
    timer,
    windowRef,
  };
}

test("starts with auto-read off and waits for a readable response", () => {
  const view = fixture();
  assert.equal(view.controller.initialize(), true);
  assert.equal(view.auto.checked, false);
  assert.equal(view.read.disabled, true);
  assert.equal(view.stop.hidden, true);
  assert.match(view.status.textContent, /giọng local/u);
  assert.equal(view.status.dataset.kind, "success");
  assert.equal(view.calls.length, 0);
});

test("conversation controls explicitly play and stop the same local response", () => {
  const view = fixture();
  const playback = view.documentRef.getElementById("chatPlayback");
  const listen = view.documentRef.getElementById("chatListenButton");
  const stop = view.documentRef.getElementById("chatStopListeningButton");
  const status = view.documentRef.getElementById("chatPlaybackStatus");
  view.controller.initialize();
  assert.equal(playback.hidden, true);
  view.controller.setResponse("Đây là câu trả lời.");
  assert.equal(playback.hidden, false);
  assert.equal(listen.disabled, false);
  assert.equal(view.calls.length, 0);
  listen.dispatchEvent({ type: "click" });
  assert.equal(view.calls[0].text, "Đây là câu trả lời.");
  assert.equal(stop.hidden, false);
  assert.equal(status.textContent, view.status.textContent);
  stop.dispatchEvent({ type: "click" });
  assert.equal(view.controller.isSpeaking(), false);
  view.controller.destroy();
  assert.equal(playback.hidden, true);
});

test("reads one response with the input language and selected rate", () => {
  const startContexts = [];
  const view = fixture({
    onBeforeStart(context) {
      startContexts.push(context);
    },
  });
  view.controller.initialize();
  view.inputLanguage.value = "en-US";
  view.rate.value = "1.2";
  view.controller.setResponse("Hello, let us practise English.");

  assert.equal(view.read.disabled, false);
  assert.equal(view.controller.speak(), true);
  assert.deepEqual(startContexts, [{ purpose: "chat_response" }]);
  assert.equal(view.calls.length, 1);
  assert.equal(view.calls[0].language, "en-US");
  assert.equal(view.calls[0].rate, 1.2);
  assert.equal(view.calls[0].text, "Hello, let us practise English.");
  assert.equal(view.stop.hidden, false);
  assert.equal(view.status.dataset.kind, "listening");

  view.calls[0].onEnd();
  assert.equal(view.controller.isSpeaking(), false);
  assert.equal(view.stop.hidden, true);
  assert.match(view.status.textContent, /Đã đọc xong/u);
  assert.equal(view.status.dataset.kind, "success");
});

test("speaks a transient dialogue message without replacing the chat response", async () => {
  const startContexts = [];
  const view = fixture({
    onBeforeStart(context) {
      startContexts.push(context);
    },
  });
  view.controller.initialize();
  view.controller.setResponse("Câu trả lời Chat vẫn được giữ lại.");

  let settled = false;
  const spoken = view.controller
    .speakMessage("Một câu ngắn. ".repeat(40))
    .then((result) => {
      settled = true;
      return result;
    });

  assert.deepEqual(startContexts, [{ purpose: "voice_dialogue" }]);
  assert.equal(view.calls[0].language, "vi-VN");
  assert.equal(view.controller.isSpeaking(), true);
  assert.equal(settled, false);
  view.calls[0].onEnd();
  assert.equal(view.calls.length, 2);
  assert.equal(settled, false);
  view.calls[1].onEnd();
  assert.deepEqual(await spoken, { spoken: true });
  assert.equal(view.controller.isSpeaking(), false);
  assert.equal(view.read.disabled, false);

  assert.equal(view.controller.speak(), true);
  assert.equal(view.calls[2].text, "Câu trả lời Chat vẫn được giữ lại.");
});

test("transient dialogue fails closed before speaking", async () => {
  const unavailable = fixture({
    adapterOptions: { voices: ["en-US"] },
  });
  unavailable.controller.initialize();
  assert.deepEqual(
    await unavailable.controller.speakMessage("Xin chào."),
    { spoken: false, reason: "local_voice_unavailable" },
  );
  assert.equal(unavailable.calls.length, 0);

  const hidden = fixture();
  hidden.controller.initialize();
  hidden.documentRef.hidden = true;
  assert.deepEqual(
    await hidden.controller.speakMessage("Xin chào."),
    { spoken: false, reason: "hidden" },
  );
  assert.equal(hidden.calls.length, 0);

  const refused = fixture({ onBeforeStart: () => false });
  refused.controller.initialize();
  assert.deepEqual(
    await refused.controller.speakMessage("Xin chào."),
    { spoken: false, reason: "handoff_refused" },
  );
  assert.equal(refused.calls.length, 0);
});

test("transient dialogue reports cancellation, synthesis error and timeout", async () => {
  const cancelled = fixture();
  cancelled.controller.initialize();
  const cancelledResult = cancelled.controller.speakMessage("Xin chào.");
  cancelled.controller.stop("");
  assert.deepEqual(await cancelledResult, {
    spoken: false,
    reason: "cancelled",
  });

  const failed = fixture();
  failed.controller.initialize();
  const failedResult = failed.controller.speakMessage("Xin chào.");
  failed.calls[0].onError("browser_internal_detail");
  assert.deepEqual(await failedResult, {
    spoken: false,
    reason: "synthesis_failed",
  });

  const timer = new FakeTimer();
  const timedOut = fixture({
    controllerOptions: {
      chunkTimeoutMilliseconds: 50,
      clearTimeoutFn: timer.clearTimeout.bind(timer),
      setTimeoutFn: timer.setTimeout.bind(timer),
    },
  });
  timedOut.controller.initialize();
  const timedOutResult = timedOut.controller.speakMessage("Xin chào.");
  timer.advance(50);
  assert.deepEqual(await timedOutResult, {
    spoken: false,
    reason: "timeout",
  });
});

test("an explicit output language overrides the input language", () => {
  const view = fixture();
  view.controller.initialize();
  view.inputLanguage.value = "vi-VN";
  view.language.value = "en-US";
  view.controller.setResponse("A short answer.");
  view.controller.speak();

  assert.equal(view.calls[0].language, "en-US");
});

test("fails closed when no matching local voice exists", () => {
  const view = fixture({ adapterOptions: { voices: ["vi-VN"] } });
  view.controller.initialize();
  view.inputLanguage.value = "en-US";
  view.inputLanguage.dispatchEvent({ type: "change" });
  view.controller.setResponse("English answer");

  assert.equal(view.read.disabled, true);
  assert.equal(view.controller.speak(), false);
  assert.equal(view.calls.length, 0);
  assert.match(view.status.textContent, /Chưa tìm thấy giọng English local/u);
});

test("does not speak when microphone ownership transfer is refused or fails", () => {
  for (const onBeforeStart of [
    () => false,
    () => {
      throw new Error("microphone handoff failed");
    },
  ]) {
    const view = fixture({ onBeforeStart });
    view.controller.initialize();
    view.controller.setResponse("Không được phát.");
    assert.equal(view.controller.speak(), false);
    assert.equal(view.calls.length, 0);
    assert.equal(view.controller.isSpeaking(), false);
  }
});

test("auto-read remains opt-in and applies only to a later response", () => {
  const view = fixture();
  view.controller.initialize();
  view.controller.setResponse("Câu trả lời đầu tiên.");
  assert.equal(view.calls.length, 0);

  view.auto.checked = true;
  view.controller.setResponse("Câu trả lời tiếp theo.");
  assert.equal(view.calls.length, 1);
  assert.equal(view.calls[0].text, "Câu trả lời tiếp theo.");
});

test("never starts auto-read while the dashboard is hidden", () => {
  const view = fixture();
  view.controller.initialize();
  view.auto.checked = true;
  view.documentRef.hidden = true;
  view.controller.setResponse("Không được phát trong nền.");

  assert.equal(view.calls.length, 0);
  assert.equal(view.controller.isSpeaking(), false);
  assert.match(view.status.textContent, /Hãy mở dashboard/u);
});

test("clearing or replacing a response cancels active speech", () => {
  const view = fixture();
  view.controller.initialize();
  view.controller.setResponse("Câu đang đọc.");
  view.controller.speak();
  const cancelBeforeClear = view.cancelCount();

  view.controller.setResponse("");
  assert.ok(view.cancelCount() > cancelBeforeClear);
  assert.equal(view.controller.isSpeaking(), false);
  assert.equal(view.read.disabled, true);
  view.calls[0].onEnd();
  assert.equal(view.calls.length, 1);
});

test("reads bounded long responses one chunk at a time", () => {
  const view = fixture();
  view.controller.initialize();
  view.controller.setResponse("Một câu ngắn. ".repeat(100));
  view.controller.speak();
  assert.equal(view.calls.length, 1);
  assert.ok(view.calls[0].text.length <= 280);

  view.calls[0].onEnd();
  assert.equal(view.calls.length, 2);
  assert.ok(view.calls[1].text.length <= 280);
  view.controller.stop();
  view.calls[1].onEnd();
  assert.equal(view.calls.length, 2);
});

test("times out a stalled browser utterance and releases the controls", () => {
  const timer = new FakeTimer();
  const view = fixture({
    controllerOptions: {
      chunkTimeoutMilliseconds: 50,
      clearTimeoutFn: timer.clearTimeout.bind(timer),
      setTimeoutFn: timer.setTimeout.bind(timer),
    },
  });
  view.controller.initialize();
  view.controller.setResponse("Câu không bao giờ phát sự kiện kết thúc.");
  view.controller.speak();
  assert.equal(view.controller.isSpeaking(), true);

  timer.advance(50);
  assert.equal(view.controller.isSpeaking(), false);
  assert.equal(view.stop.hidden, true);
  assert.match(view.status.textContent, /không phản hồi/u);
});

test("stops on hidden page and pagehide without resuming microphone", () => {
  const view = fixture();
  view.controller.initialize();
  view.controller.setResponse("Nội dung đang đọc.");
  view.controller.speak();
  view.documentRef.hidden = true;
  view.documentRef.dispatchEvent({ type: "visibilitychange" });
  assert.equal(view.controller.isSpeaking(), false);
  assert.match(view.status.textContent, /dashboard không còn hiển thị/u);

  view.documentRef.hidden = false;
  view.controller.speak();
  view.windowRef.dispatchEvent({ type: "pagehide" });
  assert.equal(view.controller.isSpeaking(), false);
});

test("refreshes local voice availability and cleans up lifecycle listeners", () => {
  const view = fixture({ adapterOptions: { voices: [] } });
  view.controller.initialize();
  view.controller.setResponse("Xin chào.");
  assert.equal(view.read.disabled, true);

  view.localLanguages.add("vi-VN");
  view.emitVoicesChanged();
  assert.equal(view.read.disabled, false);
  view.controller.destroy();
  assert.equal(view.unsubscribeCount(), 1);
  assert.equal(view.read.disabled, true);
});
