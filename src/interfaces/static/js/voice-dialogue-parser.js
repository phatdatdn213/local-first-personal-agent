import {
  VOICE_COMMAND_LIMITS,
  VOICE_WAKE_PHRASES,
} from "./voice-command-registry.js";

const TERMINAL_PUNCTUATION = /[\s.,!?;:…]+$/u;
const UNSAFE_CHARACTERS =
  /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;

function invalid(reason) {
  return Object.freeze({ kind: "unrecognized", reason });
}

function normalizedReply(value) {
  if (typeof value !== "string") return "";
  const normalized = value.normalize("NFC");
  if (
    !normalized ||
    normalized.length > VOICE_COMMAND_LIMITS.dialogueReplyCharacters ||
    UNSAFE_CHARACTERS.test(normalized)
  ) {
    return "";
  }
  return normalized
    .replace(/\s+/gu, " ")
    .trim()
    .replace(TERMINAL_PUNCTUATION, "")
    .trim()
    .toLocaleLowerCase("vi-VN");
}

function startsWithWakePhrase(value) {
  return VOICE_WAKE_PHRASES.some((wakePhrase) => {
    if (value === wakePhrase) return true;
    if (!value.startsWith(wakePhrase)) return false;
    return /[\s,.;:!?\u2026—–-]/u.test(value.charAt(wakePhrase.length));
  });
}

export function parseVoiceApprovalReply(value) {
  const reply = normalizedReply(value);
  if (!reply || startsWithWakePhrase(reply)) {
    return invalid("invalid_approval_reply");
  }
  if (reply === "cho phép" || reply === "cho phép lần này") {
    return Object.freeze({ kind: "approval_decision", decision: "once" });
  }
  if (reply === "từ chối") {
    return Object.freeze({ kind: "approval_decision", decision: "reject" });
  }
  return invalid("invalid_approval_reply");
}

export function parseVoiceContinuationReply(value) {
  const reply = normalizedReply(value);
  if (!reply || startsWithWakePhrase(reply)) {
    return invalid("invalid_continuation_reply");
  }
  if (reply === "có") {
    return Object.freeze({ kind: "continuation", continueListening: true });
  }
  if (reply === "không") {
    return Object.freeze({ kind: "continuation", continueListening: false });
  }
  return invalid("invalid_continuation_reply");
}
