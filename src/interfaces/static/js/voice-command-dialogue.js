const MAX_RESULT_MESSAGE_CHARACTERS = 600;
const UNSAFE_SPOKEN_CHARACTERS =
  /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const TECHNICAL_SPOKEN_CONTENT =
  /(?:```|`|\b(?:action_id|args|local_write|tool_call)\b\s*[:=]|\[(?:local_write|external|destructive|privileged)[^\]]*\])/iu;

export const DIALOGUE_PHASES = Object.freeze({
  approval: "approval",
  continuation: "continuation",
  nextCommand: "next_command",
  none: "none",
  resolving: "resolving",
});

export function safeVoiceSpokenMessage(value, fallback) {
  const message = String(value ?? "").normalize("NFC").trim();
  if (
    !message ||
    message.length > MAX_RESULT_MESSAGE_CHARACTERS ||
    UNSAFE_SPOKEN_CHARACTERS.test(message) ||
    TECHNICAL_SPOKEN_CONTENT.test(message)
  ) {
    return fallback;
  }
  return message;
}

export function normalizeVoiceCommandResult(value) {
  if (
    !value ||
    typeof value !== "object" ||
    typeof value.ok !== "boolean" ||
    typeof value.message !== "string" ||
    !value.message.trim() ||
    value.message.length > MAX_RESULT_MESSAGE_CHARACTERS ||
    UNSAFE_SPOKEN_CHARACTERS.test(value.message)
  ) {
    return {
      ok: false,
      message: "Không thể xác nhận kết quả của lệnh giọng nói.",
    };
  }
  if (value.dialogue !== undefined) {
    const dialogue = value.dialogue;
    if (
      dialogue?.kind !== "approval" ||
      typeof dialogue.prompt !== "string" ||
      dialogue.prompt !== value.message ||
      typeof dialogue.approval?.decide !== "function"
    ) {
      return {
        ok: false,
        message: "Không thể gắn câu xác nhận với hành động vừa tạo.",
      };
    }
  }
  return value;
}

export function voiceDialogueListeningStatus(phase, awaitingCommand) {
  if (phase === DIALOGUE_PHASES.approval) {
    return "Tôi đang chờ bạn nói “Cho phép” hoặc “Từ chối”.";
  }
  if (phase === DIALOGUE_PHASES.continuation) {
    return "Tôi đang chờ bạn nói “Có” hoặc “Không”.";
  }
  if (phase === DIALOGUE_PHASES.nextCommand) {
    return "Tôi đang nghe lệnh tiếp theo; không cần nói lại “Trợ lý”.";
  }
  if (awaitingCommand) return "Tôi đang nghe lệnh…";
  return "Đang nghe trên thiết bị; hãy bắt đầu bằng “Trợ lý”.";
}
