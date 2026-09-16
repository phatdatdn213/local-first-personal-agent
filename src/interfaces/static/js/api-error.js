const MAX_ERROR_LENGTH = 1000;

function boundedText(value) {
  return String(value ?? "").trim().slice(0, MAX_ERROR_LENGTH);
}

export function apiErrorMessage(payload, status = 0) {
  const text = boundedText(payload);
  if (text) {
    try {
      const parsed = JSON.parse(text);
      if (typeof parsed?.detail?.message === "string") {
        return boundedText(parsed.detail.message);
      }
      if (typeof parsed?.detail === "string") {
        return boundedText(parsed.detail);
      }
      if (typeof parsed?.message === "string") {
        return boundedText(parsed.message);
      }
      if (Array.isArray(parsed?.detail)) {
        const messages = parsed.detail
          .map((item) => boundedText(item?.msg))
          .filter(Boolean);
        if (messages.length) return messages.join("; ").slice(0, MAX_ERROR_LENGTH);
      }
    } catch (_) {
      // Plain-text server errors remain useful and are rendered with textContent.
    }
    return text;
  }
  return Number(status) > 0
    ? `Server trả về lỗi HTTP ${Number(status)}.`
    : "Không thể kết nối tới server.";
}
