import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/speech-synthesis-adapter.js",
    import.meta.url,
  ),
  "utf8",
);
const speech = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class FakeUtterance {
  constructor(text) {
    this.text = text;
  }
}

function voice(name, lang, localService = true) {
  return { lang, localService, name };
}

function fixture(voices = []) {
  const listeners = new Map();
  const synthesis = {
    cancelCalls: 0,
    getVoices() {
      return voices;
    },
    speakCalls: [],
    speak(utterance) {
      this.speakCalls.push(utterance);
    },
    cancel() {
      this.cancelCalls += 1;
    },
    addEventListener(type, listener) {
      listeners.set(type, listener);
    },
    removeEventListener(type, listener) {
      if (listeners.get(type) === listener) listeners.delete(type);
    },
  };
  return {
    adapter: speech.createLocalSpeechSynthesisAdapter({
      speechSynthesis: synthesis,
      SpeechSynthesisUtterance: FakeUtterance,
    }),
    listeners,
    synthesis,
  };
}

test("fails closed when browser speech synthesis is incomplete", () => {
  const adapter = speech.createLocalSpeechSynthesisAdapter({});

  assert.equal(adapter.supported, false);
  assert.deepEqual(adapter.listLocalVoices("vi-VN"), []);
  assert.equal(adapter.hasLocalVoice("vi-VN"), false);
  assert.deepEqual(
    adapter.speak({ text: "Xin chào", language: "vi-VN" }),
    { started: false, reason: "unsupported" },
  );
  assert.equal(Object.isFrozen(adapter), true);
  assert.equal(adapter.cancel(), false);
});

test("lists only local voices with exact language before base fallback", () => {
  const exact = voice("Vietnam Exact", "vi-VN");
  const base = voice("Vietnam Base", "vi");
  const regional = voice("Vietnam Other", "vi-US");
  const remote = voice("Remote", "vi-VN", false);
  const english = voice("English", "en-US");
  const { adapter } = fixture([base, remote, english, regional, exact]);

  const matches = adapter.listLocalVoices("VI-vn");
  assert.deepEqual(matches, [exact, base, regional]);
  assert.equal(Object.isFrozen(matches), true);
  assert.equal(adapter.hasLocalVoice("vi-VN"), true);
  assert.deepEqual(adapter.listLocalVoices("not_a_tag"), []);
  assert.equal(matches.includes(remote), false);
});

test("speaks with a matching preferred local voice and cleans handlers", () => {
  const first = voice("First", "en-US");
  const preferred = voice("Preferred", "en-GB");
  const remotePreferred = voice("Remote Preferred", "en-US", false);
  const { adapter, synthesis } = fixture([
    first,
    remotePreferred,
    preferred,
  ]);
  const events = [];

  const result = adapter.speak({
    text: "Hello there",
    language: "en-US",
    rate: 1.2,
    voiceName: "Preferred",
    onStart: () => events.push("start"),
    onEnd: () => events.push("end"),
    onError: (error) => events.push(error),
  });

  assert.deepEqual(result, { started: true });
  assert.equal(Object.isFrozen(result), true);
  const utterance = synthesis.speakCalls[0];
  assert.equal(utterance.text, "Hello there");
  assert.equal(utterance.lang, "en-GB");
  assert.equal(utterance.rate, 1.2);
  assert.equal(utterance.voice, preferred);
  utterance.onstart();
  utterance.onend();
  assert.deepEqual(events, ["start", "end"]);
  assert.equal(utterance.onstart, null);
  assert.equal(utterance.onend, null);
  assert.equal(utterance.onerror, null);
});

test("never uses a remote or non-matching preferred voice", () => {
  const local = voice("Local", "vi-VN");
  const remote = voice("Remote", "vi-VN", false);
  const wrongLanguage = voice("Wrong", "en-US");
  const { adapter, synthesis } = fixture([remote, wrongLanguage, local]);

  assert.deepEqual(
    adapter.speak({
      text: "Xin chào",
      language: "vi-VN",
      voiceName: "Remote",
    }),
    { started: true },
  );
  assert.equal(synthesis.speakCalls[0].voice, local);

  const unavailable = fixture([remote, wrongLanguage]).adapter.speak({
    text: "Xin chào",
    language: "vi-VN",
  });
  assert.deepEqual(unavailable, {
    started: false,
    reason: "local_voice_unavailable",
  });
});

test("validates input and fails closed when utterance cannot start", () => {
  const local = voice("Local", "vi-VN");
  const { adapter, synthesis } = fixture([local]);

  assert.deepEqual(adapter.speak({ text: "", language: "vi-VN" }), {
    started: false,
    reason: "empty_text",
  });
  assert.deepEqual(adapter.speak({ text: "Xin chào", language: "bad_tag" }), {
    started: false,
    reason: "invalid_language",
  });
  assert.deepEqual(
    adapter.speak({ text: "Xin chào", language: "vi-VN", rate: 11 }),
    { started: false, reason: "invalid_rate" },
  );

  synthesis.speak = () => {
    throw new Error("browser failed");
  };
  assert.deepEqual(adapter.speak({ text: "Xin chào", language: "vi-VN" }), {
    started: false,
    reason: "start_failed",
  });
});

test("forwards a bounded synthesis error and isolates callback failures", () => {
  const { adapter, synthesis } = fixture([voice("Local", "en-US")]);
  const errors = [];
  adapter.speak({
    text: "Hello",
    language: "en-US",
    onStart() {
      throw new Error("consumer failure");
    },
    onError(error) {
      errors.push(error);
    },
  });
  const utterance = synthesis.speakCalls[0];

  assert.doesNotThrow(() => utterance.onstart());
  utterance.onerror({ error: "network", message: "raw provider detail" });
  assert.deepEqual(errors, ["network"]);
  assert.equal(utterance.onstart, null);
  assert.equal(utterance.onend, null);
  assert.equal(utterance.onerror, null);
});

test("cancels safely and subscribes without retaining a listener", () => {
  const { adapter, listeners, synthesis } = fixture([
    voice("Local", "vi-VN"),
  ]);
  let changes = 0;
  const unsubscribe = adapter.subscribeVoicesChanged(() => {
    changes += 1;
  });

  listeners.get("voiceschanged")();
  assert.equal(changes, 1);
  unsubscribe();
  assert.equal(listeners.has("voiceschanged"), false);
  assert.equal(adapter.cancel(), true);
  assert.equal(synthesis.cancelCalls, 1);
});
