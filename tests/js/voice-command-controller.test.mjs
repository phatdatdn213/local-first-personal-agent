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
  await moduleSource("../../src/interfaces/static/js/speech-input-state.js"),
);
const adapterUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/speech-recognition-adapter.js",
  ),
);
const registryUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/voice-command-registry.js",
  ),
);
const parserUrl = dataModule(
  (
    await moduleSource(
      "../../src/interfaces/static/js/voice-command-parser.js",
    )
  ).replace('"./voice-command-registry.js"', JSON.stringify(registryUrl)),
);
const dialogueUrl = dataModule(
  (
    await moduleSource(
      "../../src/interfaces/static/js/voice-dialogue-parser.js",
    )
  ).replace('"./voice-command-registry.js"', JSON.stringify(registryUrl)),
);
const dialogueContractUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/voice-command-dialogue.js",
  ),
);
const lifecycleUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/voice-command-lifecycle.js",
  ),
);
const restartPolicyUrl = dataModule(
  await moduleSource(
    "../../src/interfaces/static/js/voice-command-restart-policy.js",
  ),
);
const controllerSource = (
  await moduleSource(
    "../../src/interfaces/static/js/voice-command-controller.js",
  )
)
  .replace('"./speech-input-state.js"', JSON.stringify(stateUrl))
  .replace('"./speech-recognition-adapter.js"', JSON.stringify(adapterUrl))
  .replace('"./voice-command-parser.js"', JSON.stringify(parserUrl))
  .replace('"./voice-dialogue-parser.js"', JSON.stringify(dialogueUrl))
  .replace('"./voice-command-dialogue.js"', JSON.stringify(dialogueContractUrl))
  .replace('"./voice-command-lifecycle.js"', JSON.stringify(lifecycleUrl))
  .replace('"./voice-command-restart-policy.js"', JSON.stringify(restartPolicyUrl))
  .replace('"./voice-command-registry.js"', JSON.stringify(registryUrl));
const voice = await import(dataModule(controllerSource));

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
  constructor() {
    super();
    this.attributes = new Map();
    this.classNames = new Set();
    this.dataset = {};
    this.disabled = false;
    this.textContent = "";
    this.classList = {
      toggle: (name, force) => {
        if (force) this.classNames.add(name);
        else this.classNames.delete(name);
      },
    };
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

class FakeDocument extends FakeEventTarget {
  constructor() {
    super();
    this.hidden = false;
    this.nodes = new Map([
      ["voiceCommandStatus", new FakeNode()],
      ["voiceCommandToggleButton", new FakeNode()],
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
    const id = this.nextId++;
    this.timers.set(id, {
      callback,
      dueAt: this.now + Math.max(0, Number(delay) || 0),
    });
    return id;
  }

  advance(milliseconds) {
    const target = this.now + milliseconds;
    while (true) {
      const next = [...this.timers.entries()]
        .filter(([, timer]) => timer.dueAt <= target)
        .sort((left, right) => {
          const dueDifference = left[1].dueAt - right[1].dueAt;
          return dueDifference || left[0] - right[0];
        })[0];
      if (!next) break;
      const [id, timer] = next;
      this.timers.delete(id);
      this.now = timer.dueAt;
      timer.callback();
    }
    this.now = target;
  }
}

function createAdapter({ availability = "available", supported = true } = {}) {
  const sessions = [];
  const adapter = {
    supported,
    async availability() {
      return availability;
    },
    createSession(callbacks) {
      const session = {
        abortCount: 0,
        callbacks,
        startCount: 0,
        abort() {
          this.abortCount += 1;
        },
        emitEnd() {
          callbacks.onEnd?.();
        },
        emitError(code) {
          callbacks.onError?.(code);
        },
        emitFinal(transcript) {
          callbacks.onResult?.([
            { 0: { transcript }, isFinal: true },
          ]);
        },
        emitInterim(transcript) {
          callbacks.onResult?.([
            { 0: { transcript }, isFinal: false },
          ]);
        },
        start() {
          this.startCount += 1;
          callbacks.onStart?.();
          return true;
        },
        stop() {
          callbacks.onEnd?.();
        },
      };
      sessions.push(session);
      return session;
    },
  };
  return { adapter, sessions };
}

function fixture({
  adapterOptions = {},
  controllerOptions = {},
  executeCommand = async () => ({ ok: true, message: "Đã xử lý." }),
  onBeforeStart = () => {},
  speakMessage = async () => ({ spoken: true }),
  cancelSpeech = () => {},
} = {}) {
  const documentRef = new FakeDocument();
  const windowRef = new FakeEventTarget();
  const timer = new FakeTimer();
  const created = createAdapter(adapterOptions);
  const controller = voice.createVoiceCommandController({
    adapter: created.adapter,
    clearTimeoutFn: timer.clearTimeout.bind(timer),
    cancelSpeech,
    documentRef,
    executeCommand,
    onBeforeStart,
    restartDelayMilliseconds: 10,
    setTimeoutFn: timer.setTimeout.bind(timer),
    speakMessage,
    speechCooldownMilliseconds: 0,
    wakeWindowMilliseconds: 80,
    windowRef,
    ...controllerOptions,
  });
  return {
    ...created,
    button: documentRef.getElementById("voiceCommandToggleButton"),
    controller,
    documentRef,
    status: documentRef.getElementById("voiceCommandStatus"),
    timer,
    windowRef,
  };
}

async function flush() {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
}

function click(node) {
  node.dispatchEvent({ type: "click" });
}

function createDeferredSpeaker() {
  const calls = [];
  return {
    calls,
    speakMessage(message, options) {
      let resolve;
      const promise = new Promise((done) => {
        resolve = done;
      });
      calls.push({ message, options, resolve });
      return promise;
    },
  };
}

function pendingTodoResult(approval) {
  const prompt =
    "Tôi chuẩn bị thêm việc mua sữa vào việc cần làm. Bạn có cho phép lần này không?";
  return {
    dialogue: { approval, kind: "approval", prompt },
    message: prompt,
    ok: true,
  };
}

test("stays off by default and ignores interim or non-wake speech", async () => {
  const commands = [];
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "done" };
    },
  });
  assert.equal(view.controller.initialize(), true);
  await flush();
  assert.equal(view.sessions.length, 0);
  assert.equal(view.button.getAttribute("aria-pressed"), "false");

  click(view.button);
  assert.equal(view.sessions.length, 1);
  view.sessions[0].emitInterim("trợ lý mở lịch");
  view.sessions[0].emitFinal("mở lịch");
  await flush();

  assert.deepEqual(commands, []);
  assert.doesNotMatch(view.status.textContent, /mở lịch/u);
  view.sessions[0].emitFinal("trợ lý mở lịch");
  await flush();
  assert.deepEqual(commands, []);
});

test("executes one exact final wake command and ignores duplicate results", async () => {
  const commands = [];
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "Đã mở." };
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  const session = view.sessions[0];

  session.emitFinal("Trợ lý, mở lịch");
  session.emitFinal("Trợ lý, mở lịch");
  await flush();

  assert.equal(session.abortCount, 1);
  assert.deepEqual(commands, [
    {
      kind: "command",
      panel: "calendar",
      panelLabel: "Lịch & nhắc",
      type: "navigate",
    },
  ]);
  assert.equal(view.button.getAttribute("aria-pressed"), "true");
});

test("waits until every recognition chunk is final", async () => {
  const commands = [];
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "Đã mở." };
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  const session = view.sessions[0];

  session.callbacks.onResult([
    { 0: { transcript: "Trợ lý" }, isFinal: true },
    { 0: { transcript: "mở lịch" }, isFinal: false },
  ]);
  await flush();
  assert.deepEqual(commands, []);
  assert.equal(session.abortCount, 0);

  session.callbacks.onResult([
    { 0: { transcript: "Trợ lý" }, isFinal: true },
    { 0: { transcript: "mở lịch" }, isFinal: true },
  ]);
  await flush();
  assert.equal(commands.length, 1);
  assert.equal(commands[0].panel, "calendar");
  assert.equal(session.abortCount, 1);
});

test("accepts a command in the eight-second window after saying only Trợ lý", async () => {
  const commands = [];
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "Đã mở." };
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitFinal("Trợ lý");
  await flush();
  assert.match(view.status.textContent, /8 giây/u);
  view.timer.advance(0);
  assert.equal(view.sessions.length, 2);
  view.sessions[1].emitFinal("mở việc cần làm");
  await flush();

  assert.equal(commands.length, 1);
  assert.equal(commands[0].type, "navigate");
  assert.equal(commands[0].panel, "todos");
});

test("does not execute a separate command after the wake window expires", async () => {
  const commands = [];
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "done" };
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  view.sessions[0].emitFinal("Trợ lý");
  await flush();
  view.timer.advance(80);

  assert.equal(view.sessions.length, 2);
  view.sessions[1].emitFinal("mở lịch");
  await flush();
  assert.deepEqual(commands, []);
});

test("stops when the executor requests it and never listens during execution", async () => {
  let resolveCommand;
  const commandResult = new Promise((resolve) => {
    resolveCommand = resolve;
  });
  const view = fixture({
    executeCommand: () => commandResult,
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  const session = view.sessions[0];
  session.emitFinal("Trợ lý, mở lịch");
  await flush();

  assert.equal(session.abortCount, 1);
  view.timer.advance(1_000);
  assert.equal(view.sessions.length, 1);
  resolveCommand({
    ok: true,
    message: "Đang chờ duyệt.",
    stopListening: true,
  });
  await flush();
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  assert.equal(view.status.textContent, "Đang chờ duyệt.");
});

test("fails closed when an executor returns a malformed result", async () => {
  const view = fixture({ executeCommand: async () => undefined });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitFinal("Trợ lý, mở lịch");
  await flush();

  assert.equal(view.status.dataset.kind, "warning");
  assert.match(view.status.textContent, /Không thể xác nhận/u);
});

test("backs off empty sessions and stops at the session quota", async () => {
  const view = fixture({
    controllerOptions: {
      listeningDurationMilliseconds: 10_000,
      maxRestartDelayMilliseconds: 40,
      maxSessionStartsPerActivation: 3,
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitEnd();
  view.timer.advance(19);
  assert.equal(view.sessions.length, 1);
  view.timer.advance(1);
  assert.equal(view.sessions.length, 2);

  view.sessions[1].emitEnd();
  view.timer.advance(39);
  assert.equal(view.sessions.length, 2);
  view.timer.advance(1);
  assert.equal(view.sessions.length, 3);

  view.sessions[2].emitEnd();
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  assert.match(view.status.textContent, /quá nhiều lần/u);
});

test("uses an absolute activation deadline and aborts the active session", async () => {
  const view = fixture({
    controllerOptions: { listeningDurationMilliseconds: 50 },
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  const session = view.sessions[0];

  view.timer.advance(50);

  assert.equal(session.abortCount, 1);
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  assert.match(view.status.textContent, /15 phút/u);
});

test("does not restart after the wall clock jumps past the deadline", async () => {
  let now = 0;
  const view = fixture({
    controllerOptions: {
      listeningDurationMilliseconds: 1_000,
      nowFn: () => now,
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  now = 2_000;
  view.sessions[0].emitEnd();

  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  view.timer.advance(5_000);
  assert.equal(view.sessions.length, 1);
});

test("stops after the command quota for one activation", async () => {
  const view = fixture({
    controllerOptions: { maxCommandsPerActivation: 1 },
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitFinal("Trợ lý, mở lịch");
  await flush();

  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  assert.match(view.status.textContent, /đủ số lệnh/u);
});

test("manual disable, hidden pages and terminal errors reject late events", async () => {
  const commands = [];
  let beforeStarts = 0;
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { ok: true, message: "done" };
    },
    onBeforeStart: () => {
      beforeStarts += 1;
    },
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  assert.equal(beforeStarts, 1);
  const first = view.sessions[0];
  view.documentRef.hidden = true;
  view.documentRef.dispatchEvent({ type: "visibilitychange" });
  assert.equal(first.abortCount, 1);
  first.emitFinal("Trợ lý, mở lịch");
  await flush();
  assert.deepEqual(commands, []);

  view.documentRef.hidden = false;
  click(view.button);
  const second = view.sessions[1];
  second.emitError("not-allowed");
  assert.equal(second.abortCount, 1);
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  second.emitFinal("Trợ lý, mở lịch");
  await flush();
  assert.deepEqual(commands, []);
});

test("unsupported browsers never start recognition", async () => {
  const view = fixture({ adapterOptions: { supported: false } });
  view.controller.initialize();
  await flush();
  assert.equal(view.button.disabled, true);
  click(view.button);
  assert.equal(view.sessions.length, 0);
  assert.match(view.status.textContent, /chưa hỗ trợ/u);
});

test("requires the wake word once, then approves and stops without repeating it", async () => {
  const decisions = [];
  const speaker = createDeferredSpeaker();
  const approval = {
    async decide(decision) {
      decisions.push(decision);
      return {
        decision,
        message: "Đã thêm việc #1: mua sữa",
        resolved: true,
      };
    },
  };
  const view = fixture({
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: speaker.speakMessage,
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();

  assert.equal(view.sessions[0].abortCount, 1);
  assert.equal(speaker.calls.length, 1);
  assert.match(speaker.calls[0].message, /cho phép lần này/u);
  assert.deepEqual(speaker.calls[0].options, {
    language: "vi-VN",
    purpose: "voice_dialogue",
  });
  view.timer.advance(5_000);
  assert.equal(view.sessions.length, 1, "microphone stays off during TTS");

  speaker.calls[0].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  assert.equal(view.sessions.length, 2);
  view.sessions[1].emitFinal("Cho phép");
  await flush();

  assert.deepEqual(decisions, ["once"]);
  assert.equal(speaker.calls.length, 2);
  assert.match(speaker.calls[1].message, /Đã thêm việc #1: mua sữa/u);
  assert.match(speaker.calls[1].message, /muốn tiếp tục chứ/u);

  speaker.calls[1].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  assert.equal(view.sessions.length, 3);
  view.sessions[2].emitFinal("Không");
  await flush();
  assert.equal(speaker.calls.length, 3);
  assert.match(speaker.calls[2].message, /dừng nghe/u);

  speaker.calls[2].resolve({ spoken: true });
  await flush();
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
  assert.match(view.status.textContent, /kết thúc hội thoại/u);
});

test("Có opens one bounded no-wake command window", async () => {
  const commands = [];
  const speaker = createDeferredSpeaker();
  const view = fixture({
    executeCommand: async (command) => {
      commands.push(command);
      return { message: `Đã mở ${command.panelLabel}.`, ok: true };
    },
    speakMessage: speaker.speakMessage,
  });
  view.controller.initialize();
  await flush();
  click(view.button);

  view.sessions[0].emitFinal("Trợ lý, mở lịch");
  await flush();
  speaker.calls[0].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  view.sessions[1].emitFinal("Có");
  await flush();

  assert.equal(speaker.calls.length, 2);
  assert.equal(speaker.calls[1].message, "Bạn cần tôi làm gì?");
  speaker.calls[1].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  view.sessions[2].emitFinal("mở việc cần làm");
  await flush();

  assert.deepEqual(
    commands.map((command) => command.panel),
    ["calendar", "todos"],
  );
  assert.equal(speaker.calls.length, 3);
});

test("approval state accepts only exact contextual replies and never always-allow", async () => {
  const decisions = [];
  const speaker = createDeferredSpeaker();
  const approval = {
    async decide(decision) {
      decisions.push(decision);
      return {
        decision,
        message: "Đã từ chối thêm việc; không có thay đổi nào được thực hiện.",
        resolved: true,
      };
    },
  };
  const view = fixture({
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: speaker.speakMessage,
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  view.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();
  speaker.calls[0].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);

  view.sessions[1].emitFinal("luôn cho phép");
  await flush();
  assert.deepEqual(decisions, []);
  assert.match(view.status.textContent, /chính xác/u);
  view.timer.advance(0);
  view.sessions[2].emitFinal("Từ chối");
  await flush();

  assert.deepEqual(decisions, ["reject"]);
  assert.equal(speaker.calls.length, 2);
});

test("approval timeout and TTS failure leave the action for the on-screen drawer", async () => {
  const decisions = [];
  const approval = {
    async decide(decision) {
      decisions.push(decision);
      return { message: "unexpected", resolved: true };
    },
  };
  const timedSpeaker = createDeferredSpeaker();
  const timed = fixture({
    controllerOptions: { dialogueReplyMilliseconds: 50 },
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: timedSpeaker.speakMessage,
  });
  timed.controller.initialize();
  await flush();
  click(timed.button);
  timed.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();
  timedSpeaker.calls[0].resolve({ spoken: true });
  await flush();
  timed.timer.advance(0);
  timed.timer.advance(50);

  assert.deepEqual(decisions, []);
  assert.equal(timed.button.getAttribute("aria-pressed"), "false");
  assert.match(timed.status.textContent, /vẫn chờ/u);

  const failed = fixture({
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: async () => ({
      reason: "local_voice_unavailable",
      spoken: false,
    }),
  });
  failed.controller.initialize();
  await flush();
  click(failed.button);
  failed.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();

  assert.equal(failed.button.getAttribute("aria-pressed"), "false");
  assert.match(failed.status.textContent, /vẫn chờ/u);
  assert.deepEqual(decisions, []);
});

test("never reads technical approval metadata aloud", async () => {
  const speaker = createDeferredSpeaker();
  const approval = {
    async decide() {
      return {
        message:
          "opaque-id — add_todo [local_write/default] args={'title': 'mua sữa'}",
        resolved: true,
      };
    },
  };
  const view = fixture({
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: speaker.speakMessage,
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  view.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();
  speaker.calls[0].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  view.sessions[1].emitFinal("Cho phép");
  await flush();

  assert.equal(speaker.calls.length, 2);
  assert.doesNotMatch(
    speaker.calls[1].message,
    /opaque-id|add_todo|local_write|args|title/u,
  );
  assert.match(speaker.calls[1].message, /xem kết quả trên màn hình/u);
});

test("the last command quota still resolves its newly staged approval", async () => {
  const decisions = [];
  const speaker = createDeferredSpeaker();
  const approval = {
    async decide(decision) {
      decisions.push(decision);
      return {
        message: "Đã thêm việc #1: mua sữa",
        resolved: true,
      };
    },
  };
  const view = fixture({
    controllerOptions: { maxCommandsPerActivation: 1 },
    executeCommand: async () => pendingTodoResult(approval),
    speakMessage: speaker.speakMessage,
  });
  view.controller.initialize();
  await flush();
  click(view.button);
  view.sessions[0].emitFinal("Trợ lý, thêm việc mua sữa");
  await flush();

  assert.equal(view.button.getAttribute("aria-pressed"), "true");
  assert.match(speaker.calls[0].message, /cho phép lần này/u);
  speaker.calls[0].resolve({ spoken: true });
  await flush();
  view.timer.advance(0);
  view.sessions[1].emitFinal("Cho phép");
  await flush();

  assert.deepEqual(decisions, ["once"]);
  assert.match(speaker.calls[1].message, /đạt giới hạn lệnh/u);
  speaker.calls[1].resolve({ spoken: true });
  await flush();
  assert.equal(view.button.getAttribute("aria-pressed"), "false");
});
