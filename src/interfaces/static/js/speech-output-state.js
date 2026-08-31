export const OUTPUT_LANGUAGE_FOLLOW_INPUT = "input";

export const SPEECH_OUTPUT_LANGUAGES = Object.freeze([
  OUTPUT_LANGUAGE_FOLLOW_INPUT,
  "vi-VN",
  "en-US",
]);

export const SPEECH_OUTPUT_RATES = Object.freeze([0.8, 1, 1.2]);

export const MAX_OUTPUT_CHARACTERS = 6_000;
export const MAX_OUTPUT_CHUNK_CHARACTERS = 280;

const DEFAULT_OUTPUT_LANGUAGE = "vi-VN";
const DEFAULT_OUTPUT_RATE = 1;
const RESOLVED_OUTPUT_LANGUAGES = new Set(["vi-VN", "en-US"]);
const OUTPUT_RATE_VALUES = new Set(SPEECH_OUTPUT_RATES);
const SENTENCE_ENDINGS = new Set([".", "!", "?", "…"]);
const SENTENCE_CLOSERS = new Set([
  '"',
  "'",
  ")",
  "]",
  "}",
  "’",
  "”",
]);

export function normalizeSpeechOutputLanguage(selected, input) {
  if (RESOLVED_OUTPUT_LANGUAGES.has(selected)) return selected;
  return RESOLVED_OUTPUT_LANGUAGES.has(input)
    ? input
    : DEFAULT_OUTPUT_LANGUAGE;
}

export function normalizeSpeechOutputRate(value) {
  let parsed = value;
  if (typeof value === "string" && value.trim() === value && value) {
    parsed = Number(value);
  }
  return OUTPUT_RATE_VALUES.has(parsed) ? parsed : DEFAULT_OUTPUT_RATE;
}

function normalizedLimit(value, fallback) {
  return Number.isSafeInteger(value) && value > 0
    ? Math.min(value, fallback)
    : fallback;
}

function outputLimits(options) {
  if (!options || typeof options !== "object" || Array.isArray(options)) {
    return {
      characters: MAX_OUTPUT_CHARACTERS,
      chunkCharacters: MAX_OUTPUT_CHUNK_CHARACTERS,
    };
  }
  return {
    characters: normalizedLimit(
      options.maxCharacters,
      MAX_OUTPUT_CHARACTERS,
    ),
    chunkCharacters: normalizedLimit(
      options.maxChunkCharacters,
      MAX_OUTPUT_CHUNK_CHARACTERS,
    ),
  };
}

function normalizeOutputText(value) {
  return String(value ?? "").replace(/\s+/gu, " ").trim();
}

function preferredChunkLength(characters, maximum) {
  if (characters.length <= maximum) return characters.length;

  let sentenceBoundary = 0;
  let wordBoundary = 0;
  for (let index = 0; index < maximum; index += 1) {
    const character = characters[index];
    if (character === " " && index > 0) wordBoundary = index;
    if (!SENTENCE_ENDINGS.has(character)) continue;

    let boundary = index + 1;
    while (
      boundary < maximum &&
      SENTENCE_CLOSERS.has(characters[boundary])
    ) {
      boundary += 1;
    }
    if (
      boundary <= maximum &&
      (boundary === characters.length || characters[boundary] === " ")
    ) {
      sentenceBoundary = boundary;
    }
  }
  return sentenceBoundary || wordBoundary || maximum;
}

function chunkOutputCharacters(characters, maximum) {
  const chunks = [];
  let remaining = characters;
  while (remaining.length > 0) {
    const chunkLength = preferredChunkLength(remaining, maximum);
    const chunk = remaining.slice(0, chunkLength).join("").trim();
    if (chunk) chunks.push(chunk);
    remaining = remaining.slice(chunkLength);
    while (remaining[0] === " ") remaining = remaining.slice(1);
  }
  return Object.freeze(chunks);
}

export function prepareSpeechOutputText(value, options = undefined) {
  const normalized = normalizeOutputText(value);
  const allCharacters = Array.from(normalized);
  const limits = outputLimits(options);
  const limitedCharacters = allCharacters.slice(0, limits.characters);
  while (limitedCharacters.at(-1) === " ") limitedCharacters.pop();

  return Object.freeze({
    chunks: chunkOutputCharacters(
      limitedCharacters,
      limits.chunkCharacters,
    ),
    truncated: limitedCharacters.length < allCharacters.length,
    characterCount: limitedCharacters.length,
  });
}
