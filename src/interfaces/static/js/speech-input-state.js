export const DEFAULT_SPEECH_INPUT_LANGUAGE = "vi-VN";

export const SPEECH_INPUT_LANGUAGES = Object.freeze([
  Object.freeze({ value: "vi-VN", label: "Tiếng Việt" }),
  Object.freeze({ value: "en-US", label: "English (US)" }),
]);

const ALLOWED_INPUT_TYPES = new Set(["text", "search"]);
const SPEECH_LANGUAGE_VALUES = new Set(
  SPEECH_INPUT_LANGUAGES.map((language) => language.value),
);

export function normalizeSpeechInputLanguage(value) {
  return SPEECH_LANGUAGE_VALUES.has(value)
    ? value
    : DEFAULT_SPEECH_INPUT_LANGUAGE;
}

export function isSpeechInputDecoratable(control) {
  if (
    !control ||
    control.dataset?.speechInput !== "true" ||
    control.readOnly === true ||
    control.hidden === true
  ) {
    return false;
  }
  const tagName = String(control.tagName || "").toLowerCase();
  if (tagName === "textarea") return true;
  if (tagName !== "input") return false;
  const inputType = String(control.type || "text").toLowerCase();
  return ALLOWED_INPUT_TYPES.has(inputType);
}

export function isSpeechInputEligible(control) {
  return (
    isSpeechInputDecoratable(control) &&
    control.disabled !== true &&
    !control.closest?.("[hidden]")
  );
}

function boundedSelection(value, start, end) {
  const fallback = value.length;
  const normalizedStart = Number.isSafeInteger(start)
    ? Math.min(value.length, Math.max(0, start))
    : fallback;
  const normalizedEnd = Number.isSafeInteger(end)
    ? Math.min(value.length, Math.max(normalizedStart, end))
    : normalizedStart;
  return [normalizedStart, normalizedEnd];
}

function safeUtf16Slice(value, maximumCodeUnits) {
  if (maximumCodeUnits >= value.length) return value;
  if (maximumCodeUnits <= 0) return "";
  let sliced = value.slice(0, maximumCodeUnits);
  const lastCodeUnit = sliced.charCodeAt(sliced.length - 1);
  if (lastCodeUnit >= 0xd800 && lastCodeUnit <= 0xdbff) {
    sliced = sliced.slice(0, -1);
  }
  return sliced;
}

function normalizedTranscript(value) {
  return String(value ?? "").replace(/\s+/gu, " ").trim();
}

export function insertSpeechTranscript({
  value,
  selectionStart,
  selectionEnd,
  transcript,
  maxLength,
}) {
  const originalValue = String(value ?? "");
  const spokenText = normalizedTranscript(transcript);
  const [start, end] = boundedSelection(
    originalValue,
    selectionStart,
    selectionEnd,
  );
  if (!spokenText) {
    return Object.freeze({
      caret: start,
      changed: false,
      insertedText: "",
      truncated: false,
      value: originalValue,
    });
  }

  const prefix = originalValue.slice(0, start);
  const suffix = originalValue.slice(end);
  const leadingSpace =
    prefix &&
    !/\s$/u.test(prefix) &&
    !/^[,.;:!?)}\]]/u.test(spokenText)
      ? " "
      : "";
  const trailingSpace =
    suffix &&
    !/^\s/u.test(suffix) &&
    !/^[,.;:!?)}\]]/u.test(suffix)
      ? " "
      : "";
  const parsedMaxLength = Number(maxLength);
  const boundedMaxLength =
    Number.isSafeInteger(parsedMaxLength) && parsedMaxLength > 0
      ? parsedMaxLength
      : null;
  const availableCodeUnits =
    boundedMaxLength === null
      ? Number.POSITIVE_INFINITY
      : boundedMaxLength - prefix.length - suffix.length;
  if (availableCodeUnits <= leadingSpace.length) {
    return Object.freeze({
      caret: start,
      changed: false,
      insertedText: "",
      truncated: true,
      value: originalValue,
    });
  }

  const transcriptBudget = Number.isFinite(availableCodeUnits)
    ? availableCodeUnits - leadingSpace.length
    : spokenText.length;
  const insertedText = safeUtf16Slice(spokenText, transcriptBudget);
  if (!insertedText) {
    return Object.freeze({
      caret: start,
      changed: false,
      insertedText: "",
      truncated: true,
      value: originalValue,
    });
  }
  const transcriptWasTruncated = insertedText.length < spokenText.length;
  const remainingCodeUnits =
    availableCodeUnits - leadingSpace.length - insertedText.length;
  const appliedTrailingSpace =
    !transcriptWasTruncated && remainingCodeUnits >= trailingSpace.length
      ? trailingSpace
      : "";
  const insertion = leadingSpace + insertedText + appliedTrailingSpace;
  return Object.freeze({
    caret: prefix.length + leadingSpace.length + insertedText.length,
    changed: true,
    insertedText,
    truncated:
      transcriptWasTruncated || appliedTrailingSpace !== trailingSpace,
    value: prefix + insertion + suffix,
  });
}

export function collectSpeechRecognitionResults(results) {
  const finalParts = [];
  let hasInterim = false;
  for (const result of Array.from(results ?? [])) {
    const transcript = normalizedTranscript(result?.[0]?.transcript);
    if (!transcript) continue;
    if (result.isFinal === true) {
      finalParts.push(transcript);
    } else {
      hasInterim = true;
    }
  }
  return Object.freeze({
    finalTranscript: finalParts.join(" "),
    hasInterim,
  });
}

export function speechInputErrorMessage(code) {
  const messages = {
    "audio-capture": "Không tìm thấy microphone khả dụng.",
    "language-not-supported":
      "Gói ngôn ngữ trên thiết bị chưa sẵn sàng.",
    network:
      "Nhận dạng trên thiết bị không khả dụng; hệ thống không chuyển âm thanh lên cloud.",
    "no-speech": "Không nghe rõ giọng nói. Nội dung cũ vẫn được giữ nguyên.",
    "not-allowed": "Trình duyệt chưa được cấp quyền sử dụng microphone.",
    "service-not-allowed":
      "Trình duyệt đã chặn dịch vụ nhận dạng giọng nói.",
  };
  return messages[code] ?? "Không thể nhận dạng giọng nói trên thiết bị.";
}
