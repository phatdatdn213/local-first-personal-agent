import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/speech-output-state.js",
    import.meta.url,
  ),
  "utf8",
);
const speech = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("exports the bounded language and rate allowlists", () => {
  assert.equal(speech.OUTPUT_LANGUAGE_FOLLOW_INPUT, "input");
  assert.deepEqual(speech.SPEECH_OUTPUT_LANGUAGES, [
    "input",
    "vi-VN",
    "en-US",
  ]);
  assert.deepEqual(speech.SPEECH_OUTPUT_RATES, [0.8, 1, 1.2]);
  assert.equal(speech.MAX_OUTPUT_CHARACTERS, 6_000);
  assert.equal(speech.MAX_OUTPUT_CHUNK_CHARACTERS, 280);
  assert.equal(Object.isFrozen(speech.SPEECH_OUTPUT_LANGUAGES), true);
  assert.equal(Object.isFrozen(speech.SPEECH_OUTPUT_RATES), true);
});

test("resolves follow-input language and safely defaults invalid values", () => {
  assert.equal(
    speech.normalizeSpeechOutputLanguage("input", "en-US"),
    "en-US",
  );
  assert.equal(
    speech.normalizeSpeechOutputLanguage("input", "vi-VN"),
    "vi-VN",
  );
  assert.equal(
    speech.normalizeSpeechOutputLanguage("vi-VN", "en-US"),
    "vi-VN",
  );
  assert.equal(
    speech.normalizeSpeechOutputLanguage("invalid", "en-US"),
    "en-US",
  );
  assert.equal(
    speech.normalizeSpeechOutputLanguage("invalid", "invalid"),
    "vi-VN",
  );
});

test("normalizes only the explicit speech rates", () => {
  assert.equal(speech.normalizeSpeechOutputRate(0.8), 0.8);
  assert.equal(speech.normalizeSpeechOutputRate("1.2"), 1.2);
  for (const invalid of [null, "", " 1.2 ", 0.9, Infinity, {}]) {
    assert.equal(speech.normalizeSpeechOutputRate(invalid), 1);
  }
});

test("normalizes whitespace and returns deeply frozen prepared state", () => {
  const prepared = speech.prepareSpeechOutputText(
    "  Xin\n\tchào.   Hôm nay tốt.  ",
  );
  assert.deepEqual(prepared, {
    chunks: ["Xin chào. Hôm nay tốt."],
    truncated: false,
    characterCount: 22,
  });
  assert.equal(Object.isFrozen(prepared), true);
  assert.equal(Object.isFrozen(prepared.chunks), true);
  assert.deepEqual(speech.prepareSpeechOutputText(null).chunks, []);
});

test("prefers sentence then word boundaries when forming chunks", () => {
  const prepared = speech.prepareSpeechOutputText(
    "Xin chào. Tôi đang làm việc hôm nay.",
    { maxCharacters: 100, maxChunkCharacters: 18 },
  );
  assert.deepEqual(prepared.chunks, [
    "Xin chào.",
    "Tôi đang làm việc",
    "hôm nay.",
  ]);
  assert.equal(
    prepared.chunks.every(
      (chunk) => Array.from(chunk).length <= 18,
    ),
    true,
  );
});

test("limits Unicode characters without leaving half a surrogate pair", () => {
  const prepared = speech.prepareSpeechOutputText("A😀BCDEF", {
    maxCharacters: 4,
    maxChunkCharacters: 3,
  });
  assert.deepEqual(prepared, {
    chunks: ["A😀B", "C"],
    truncated: true,
    characterCount: 4,
  });
  assert.equal(Array.from(prepared.chunks.join("")).length, 4);
  assert.equal(prepared.chunks.join(""), "A😀BC");
  assert.doesNotMatch(prepared.chunks.join(""), /[\uD800-\uDFFF]/u);
});

test("enforces the production total and chunk ceilings", () => {
  const prepared = speech.prepareSpeechOutputText(
    "😀".repeat(speech.MAX_OUTPUT_CHARACTERS + 1),
    {
      maxCharacters: speech.MAX_OUTPUT_CHARACTERS + 100,
      maxChunkCharacters: speech.MAX_OUTPUT_CHUNK_CHARACTERS + 100,
    },
  );
  assert.equal(prepared.characterCount, speech.MAX_OUTPUT_CHARACTERS);
  assert.equal(prepared.truncated, true);
  assert.equal(
    prepared.chunks.every(
      (chunk) =>
        Array.from(chunk).length <= speech.MAX_OUTPUT_CHUNK_CHARACTERS,
    ),
    true,
  );
  assert.equal(
    Array.from(prepared.chunks.join("")).length,
    speech.MAX_OUTPUT_CHARACTERS,
  );
});
