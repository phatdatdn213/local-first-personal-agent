import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/speech-input-state.js",
    import.meta.url,
  ),
  "utf8",
);
const speech = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function control(overrides = {}) {
  return {
    closest: () => null,
    dataset: { speechInput: "true" },
    disabled: false,
    hidden: false,
    readOnly: false,
    tagName: "INPUT",
    type: "text",
    ...overrides,
  };
}

test("speech input uses an explicit text/textarea allowlist", () => {
  assert.equal(speech.isSpeechInputEligible(control()), true);
  assert.equal(
    speech.isSpeechInputEligible(control({ tagName: "TEXTAREA" })),
    true,
  );
  assert.equal(
    speech.isSpeechInputEligible(control({ type: "search" })),
    true,
  );
  for (const type of ["password", "number", "date", "datetime-local"]) {
    assert.equal(speech.isSpeechInputEligible(control({ type })), false);
  }
  assert.equal(
    speech.isSpeechInputEligible(
      control({ dataset: { speechInput: "off" } }),
    ),
    false,
  );
  assert.equal(speech.isSpeechInputEligible(control({ disabled: true })), false);
  assert.equal(speech.isSpeechInputEligible(control({ readOnly: true })), false);
  assert.equal(
    speech.isSpeechInputEligible(control({ closest: () => ({ hidden: true }) })),
    false,
  );
});

test("inserts normalized Vietnamese speech at the caret or selection", () => {
  const appended = speech.insertSpeechTranscript({
    value: "Hôm nay",
    selectionStart: 7,
    selectionEnd: 7,
    transcript: "  tôi   hoàn thành báo cáo  ",
    maxLength: 100,
  });
  assert.equal(appended.value, "Hôm nay tôi hoàn thành báo cáo");
  assert.equal(appended.caret, appended.value.length);

  const replaced = speech.insertSpeechTranscript({
    value: "Tôi làm việc cũ hôm nay.",
    selectionStart: 8,
    selectionEnd: 15,
    transcript: "báo cáo mới",
    maxLength: 100,
  });
  assert.equal(replaced.value, "Tôi làm báo cáo mới hôm nay.");

  const beforePunctuation = speech.insertSpeechTranscript({
    value: "Xin chào.",
    selectionStart: 8,
    selectionEnd: 8,
    transcript: "bạn",
    maxLength: 100,
  });
  assert.equal(beforePunctuation.value, "Xin chào bạn.");
});

test("respects maxlength and never leaves half a surrogate pair", () => {
  const limited = speech.insertSpeechTranscript({
    value: "A",
    selectionStart: 1,
    selectionEnd: 1,
    transcript: "😀 báo cáo",
    maxLength: 4,
  });
  assert.equal(limited.value, "A 😀");
  assert.equal(limited.truncated, true);
  assert.equal(limited.value.length, 4);

  const full = speech.insertSpeechTranscript({
    value: "Đã đủ",
    selectionStart: 6,
    selectionEnd: 6,
    transcript: "thêm",
    maxLength: 6,
  });
  assert.equal(full.changed, false);
  assert.equal(full.value, "Đã đủ");
});

test("commits final recognition chunks without duplicating interim text", () => {
  const first = [{ 0: { transcript: "xin chào" }, isFinal: true }];
  const interim = { 0: { transcript: "tạm thời" }, isFinal: false };
  const result = speech.collectSpeechRecognitionResults([...first, interim]);
  assert.deepEqual(result, {
    finalTranscript: "xin chào",
    hasInterim: true,
  });
});

test("maps browser failures to bounded natural-language messages", () => {
  assert.match(speech.speechInputErrorMessage("not-allowed"), /microphone/u);
  assert.match(speech.speechInputErrorMessage("network"), /không chuyển/u);
  assert.equal(
    speech.speechInputErrorMessage("raw-secret-browser-error"),
    "Không thể nhận dạng giọng nói trên thiết bị.",
  );
  assert.equal(speech.normalizeSpeechInputLanguage("en-US"), "en-US");
  assert.equal(speech.normalizeSpeechInputLanguage("invalid"), "vi-VN");
});
