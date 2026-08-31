import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/speech-recognition-adapter.js",
    import.meta.url,
  ),
  "utf8",
);
const speech = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class LocalRecognition {
  static availabilityResult = "available";
  static availableCalls = [];
  static installCalls = [];
  static instances = [];

  static async available(options) {
    this.availableCalls.push(options);
    return this.availabilityResult;
  }

  static async install(options) {
    this.installCalls.push(options);
    return true;
  }

  constructor() {
    this.processLocally = false;
    this.startedWithLocal = null;
    LocalRecognition.instances.push(this);
  }

  abort() {
    this.aborted = true;
  }

  start() {
    this.startedWithLocal = this.processLocally;
    this.onstart?.();
  }

  stop() {
    this.stopped = true;
    this.onend?.();
  }
}

test("fails closed without a secure, enforceable on-device contract", async () => {
  const insecure = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: false,
    SpeechRecognition: LocalRecognition,
  });
  assert.equal(insecure.supported, false);
  assert.equal(await insecure.availability("vi-VN"), "unsupported");

  class CloudOnlyRecognition {
    static async available() {
      return "available";
    }
    static async install() {
      return true;
    }
  }
  const cloudOnly = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: true,
    SpeechRecognition: CloudOnlyRecognition,
    webkitSpeechRecognition: LocalRecognition,
  });
  assert.equal(cloudOnly.supported, false);
  assert.equal(cloudOnly.createSession({ language: "vi-VN" }), null);

  class ThrowingLocalSetter {
    static async available() {
      return "available";
    }
    static async install() {
      return true;
    }
    get processLocally() {
      return false;
    }
    set processLocally(_value) {
      throw new Error("readonly implementation");
    }
  }
  const readonlyLocal = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: true,
    SpeechRecognition: ThrowingLocalSetter,
  });
  assert.equal(readonlyLocal.supported, false);
});

test("checks and installs only an explicit local language pack", async () => {
  LocalRecognition.availableCalls = [];
  LocalRecognition.installCalls = [];
  const adapter = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: true,
    SpeechRecognition: LocalRecognition,
  });

  assert.equal(adapter.supported, true);
  assert.equal(await adapter.availability("vi-VN"), "available");
  assert.deepEqual(LocalRecognition.availableCalls, [
    { langs: ["vi-VN"], processLocally: true },
  ]);
  assert.equal(await adapter.install("vi-VN"), true);
  assert.deepEqual(LocalRecognition.installCalls, [
    { langs: ["vi-VN"], processLocally: true },
  ]);
});

test("sets processLocally before recording and forwards bounded events", () => {
  LocalRecognition.instances = [];
  const adapter = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: true,
    SpeechRecognition: LocalRecognition,
  });
  const calls = [];
  const session = adapter.createSession({
    language: "vi-VN",
    onEnd: () => calls.push("end"),
    onError: (error) => calls.push(error),
    onResult: (results) => calls.push(results),
    onStart: () => calls.push("start"),
  });

  assert.equal(session.start(), true);
  const instance = LocalRecognition.instances.at(-1);
  assert.equal(instance.startedWithLocal, true);
  assert.equal(instance.lang, "vi-VN");
  assert.equal(instance.continuous, false);
  instance.onresult({ results: ["result"] });
  instance.onerror({ error: "not-allowed", message: "raw detail" });
  session.stop();
  assert.deepEqual(calls, ["start", ["result"], "not-allowed", "end"]);
});

test("partial browser setters fail closed without throwing from a click", () => {
  class PartialRecognition {
    static async available() {
      return "available";
    }
    static async install() {
      return true;
    }
    constructor() {
      this.processLocally = false;
    }
    set lang(_value) {
      throw new Error("unsupported language setter");
    }
  }
  const adapter = speech.createOnDeviceSpeechRecognitionAdapter({
    isSecureContext: true,
    SpeechRecognition: PartialRecognition,
  });

  assert.equal(adapter.supported, true);
  assert.doesNotThrow(() => {
    assert.equal(adapter.createSession({ language: "vi-VN" }), null);
  });
});
