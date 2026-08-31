import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const runtimeModule = await import(
  dataModule(
    await readFile(
      new URL(
        "../../src/interfaces/static/js/voice-speech-runtime.js",
        import.meta.url,
      ),
      "utf8",
    ),
  )
);

function fixture({ rejectInput = false } = {}) {
  const calls = [];
  const destroyed = [];
  const controller = (kind, extra = {}) => ({
    destroy() {
      destroyed.push(kind);
    },
    ...extra,
  });
  const output = controller("output", {
    setResponse(value) {
      calls.push(["response", value]);
    },
    speakMessage: async () => ({ spoken: true }),
    stop() {},
  });
  const input = controller("input", { abort() {} });
  const voice = controller("voice", { disable() {} });
  const loaders = {
    async execution() {
      calls.push("execution");
      return { createVoiceCommandExecutor: () => async () => ({ ok: true }) };
    },
    async input() {
      calls.push("input");
      if (rejectInput) throw new Error("unsupported");
      return { initializeSpeechInput: () => input };
    },
    async output() {
      calls.push("output");
      return { initializeSpeechOutput: () => output };
    },
    async requests() {
      calls.push("requests");
      return {
        buildVoiceCalendarRequest: () => "calendar",
        buildVoiceTodoRequest: () => "todo",
      };
    },
    async voice() {
      calls.push("voice");
      return { initializeVoiceCommand: () => voice };
    },
  };
  return {
    calls,
    destroyed,
    runtime: runtimeModule.createOptionalVoiceSpeechRuntime({ loaders }),
  };
}

test("optional runtime does not import speech or open microphone before explicit enable", () => {
  const { calls, runtime } = fixture();
  assert.deepEqual(runtime.getStatus(), {
    speechInput: false,
    speechOutput: false,
    state: "disabled",
    voiceCommand: false,
  });
  assert.deepEqual(calls, []);
});

test("optional runtime initializes once, keeps response local and cleans controllers", async () => {
  const { calls, destroyed, runtime } = fixture();
  runtime.setResponse("Câu trả lời local");
  const first = runtime.initialize();
  const second = runtime.initialize();
  assert.equal(first, second);
  assert.equal((await first).state, "ready");
  assert.equal(calls.filter((entry) => entry === "output").length, 1);
  assert.deepEqual(calls.find((entry) => Array.isArray(entry)), [
    "response",
    "Câu trả lời local",
  ]);
  runtime.destroy();
  assert.deepEqual(destroyed, ["voice", "input", "output"]);
  assert.equal(runtime.getStatus().state, "disabled");
});

test("unsupported speech input is isolated as partial availability", async () => {
  const { runtime } = fixture({ rejectInput: true });
  const status = await runtime.initialize();
  assert.equal(status.state, "partial");
  assert.equal(status.speechInput, false);
  assert.equal(status.speechOutput, true);
  assert.equal(status.voiceCommand, true);
  runtime.destroy();
});

test("destroy during lazy import prevents late controller activation", async () => {
  let resolveOutput;
  let outputInitializations = 0;
  const outputPromise = new Promise((resolve) => {
    resolveOutput = resolve;
  });
  const runtime = runtimeModule.createOptionalVoiceSpeechRuntime({
    loaders: {
      execution: async () => ({}),
      input: async () => ({}),
      output: () => outputPromise,
      requests: async () => ({}),
      voice: async () => ({}),
    },
  });
  const pending = runtime.initialize();
  runtime.destroy();
  resolveOutput({
    initializeSpeechOutput() {
      outputInitializations += 1;
      return null;
    },
  });
  await pending;
  assert.equal(outputInitializations, 0);
  assert.equal(runtime.getStatus().state, "disabled");
});
