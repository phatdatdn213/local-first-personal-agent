import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

async function load(path) {
  return import(dataModule(await readFile(new URL(path, import.meta.url), "utf8")));
}

class FakeTarget {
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
      (this.listeners.get(type) ?? []).filter((entry) => entry !== listener),
    );
  }

  listenerCount(type) {
    return (this.listeners.get(type) ?? []).length;
  }
}

const lifecycle = await load(
  "../../src/interfaces/static/js/voice-command-lifecycle.js",
);
const policy = await load(
  "../../src/interfaces/static/js/voice-command-restart-policy.js",
);
const dialogue = await load(
  "../../src/interfaces/static/js/voice-command-dialogue.js",
);

test("voice lifecycle does not duplicate and removes every bound listener", () => {
  const target = new FakeTarget();
  const controller = lifecycle.createVoiceCommandLifecycle();
  const handler = () => {};
  assert.equal(controller.initialize((listen) => listen(target, "click", handler)), true);
  assert.equal(controller.initialize(() => {}), false);
  assert.equal(target.listenerCount("click"), 1);
  assert.equal(controller.destroy(), true);
  assert.equal(target.listenerCount("click"), 0);
  assert.equal(controller.destroy(), false);
});

test("voice restart policy preserves deadline, quota and bounded backoff", () => {
  let now = 100;
  const restart = policy.createVoiceCommandRestartPolicy({
    listeningDurationMilliseconds: 1_000,
    maxRestartDelayMilliseconds: 8_000,
    maxSessionStartsPerActivation: 2,
    nowFn: () => now,
    restartDelayMilliseconds: 500,
  });
  assert.equal(restart.availability().reason, "inactive");
  assert.equal(restart.activate(), 1_100);
  assert.equal(restart.nextDelay(), 500);
  restart.noteEmptySession();
  assert.equal(restart.nextDelay(), 1_000);
  restart.noteEmptySession();
  restart.noteEmptySession();
  restart.noteEmptySession();
  restart.noteEmptySession();
  assert.equal(restart.nextDelay(), 8_000);
  restart.noteTranscript();
  assert.equal(restart.nextDelay(), 500);
  restart.noteSessionStart();
  restart.noteSessionStart();
  assert.equal(restart.availability().reason, "session_quota");
  restart.activate();
  now = 1_100;
  assert.equal(restart.availability().reason, "deadline");
});

test("dialogue boundary rejects technical speech and malformed approvals", () => {
  assert.equal(
    dialogue.safeVoiceSpokenMessage("tool_call: delete", "fallback"),
    "fallback",
  );
  assert.deepEqual(dialogue.normalizeVoiceCommandResult(null), {
    message: "Không thể xác nhận kết quả của lệnh giọng nói.",
    ok: false,
  });
  assert.deepEqual(
    dialogue.normalizeVoiceCommandResult({
      dialogue: { kind: "approval", prompt: "Khác" },
      message: "Cho phép?",
      ok: true,
    }),
    {
      message: "Không thể gắn câu xác nhận với hành động vừa tạo.",
      ok: false,
    },
  );
});

test("dialogue status remains explicit for approval and continuation", () => {
  assert.match(
    dialogue.voiceDialogueListeningStatus(dialogue.DIALOGUE_PHASES.approval, false),
    /“Cho phép” hoặc “Từ chối”/u,
  );
  assert.match(
    dialogue.voiceDialogueListeningStatus(dialogue.DIALOGUE_PHASES.continuation, false),
    /“Có” hoặc “Không”/u,
  );
});
