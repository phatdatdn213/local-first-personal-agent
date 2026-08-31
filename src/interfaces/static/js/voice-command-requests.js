const SAFE_TITLE = /^[^\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069"“”‘’`;]+$/u;
const TIMEZONE_AWARE_ISO =
  /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})$/u;

function safeTitle(value, maximum) {
  const title = String(value ?? "").normalize("NFC").replace(/\s+/gu, " ").trim();
  if (
    !title ||
    title.length > maximum ||
    !/[\p{L}\p{N}]/u.test(title) ||
    !SAFE_TITLE.test(title)
  ) {
    throw new TypeError("Voice action title is invalid.");
  }
  return title;
}

export function buildVoiceTodoRequest({ title } = {}) {
  return `Thêm việc cần làm: ${safeTitle(title, 256)}`;
}

export function buildVoiceCalendarRequest({ startAt, title } = {}) {
  const normalizedStart = String(startAt ?? "").trim();
  if (!TIMEZONE_AWARE_ISO.test(normalizedStart)) {
    throw new TypeError("Voice calendar time is invalid.");
  }
  return (
    `Tạo sự kiện "${safeTitle(title, 200)}" ` +
    `bắt đầu lúc ${normalizedStart}, chỉ lưu trên máy`
  );
}
