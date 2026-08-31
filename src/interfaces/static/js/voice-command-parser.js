import {
  VOICE_COMMAND_LIMITS,
  VOICE_COMMAND_PREFIXES,
  VOICE_EXACT_COMMANDS,
  VOICE_NAVIGATION_TARGETS,
  VOICE_WAKE_PHRASES,
} from "./voice-command-registry.js";

const LEADING_SEPARATOR = /^[\s,.;:!?—–-]+/u;
const TRAILING_SEPARATOR = /[\s,.;:!?—–-]+$/u;
const UNSAFE_CHARACTERS =
  /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/u;
const UNSAFE_WRITE_SYNTAX = /[;`]|&&|\|\|/u;
const SECOND_SENTENCE = /[.!?]\s+\S/u;
const SECOND_WRITE_ACTION =
  /(?:,|\b(?:rồi|sau\s+đó|đồng\s+thời|and\s+then)\b)\s*(?:(?:hãy|please)\s+)?(?:thêm|tạo|xóa|gửi|duyệt|cho\s+phép|lên\s+lịch)\b/iu;
const CALENDAR_WORD_DATE =
  /^(?<title>.+?)\s+ngày\s+(?<day>[0-9]{1,2})\s+tháng\s+(?<month>[0-9]{1,2})\s+năm\s+(?<year>[0-9]{4})\s+lúc\s+(?<hour>[0-9]{1,2})(?:\s+giờ)?(?:\s+(?<minute>[0-9]{1,2})(?:\s+phút)?)?$/iu;
const CALENDAR_NUMERIC_DATE =
  /^(?<title>.+?)\s+ngày\s+(?<day>[0-9]{1,2})[\/-](?<month>[0-9]{1,2})[\/-](?<year>[0-9]{4})\s+lúc\s+(?<hour>[0-9]{1,2})(?::(?<minute>[0-9]{2})|(?:\s+giờ)(?:\s+(?<minuteWords>[0-9]{1,2})(?:\s+phút)?)?)?$/iu;
const QUOTE_CHARACTERS = /["“”‘’]/u;

function spokenText(value) {
  const text = String(value ?? "").normalize("NFC");
  if (!text || UNSAFE_CHARACTERS.test(text)) return "";
  return text.replace(/\s+/gu, " ").trim();
}

function comparable(value) {
  return spokenText(value).toLocaleLowerCase("vi-VN");
}

function withoutTrailingSeparator(value) {
  return spokenText(value).replace(TRAILING_SEPARATOR, "").trim();
}

function prefixedPayload(commandText, prefixes) {
  const normalized = comparable(commandText);
  const longestFirst = [...prefixes].sort(
    (left, right) => right.length - left.length,
  );
  for (const prefix of longestFirst) {
    if (normalized === prefix) return "";
    if (!normalized.startsWith(prefix)) continue;
    const boundary = normalized.charAt(prefix.length);
    if (!/[\s,.;:!?—–-]/u.test(boundary)) continue;
    return spokenText(commandText)
      .slice(prefix.length)
      .replace(LEADING_SEPARATOR, "")
      .trim();
  }
  return null;
}

function navigationTarget(value) {
  const target = comparable(withoutTrailingSeparator(value));
  return (
    VOICE_NAVIGATION_TARGETS.find((item) =>
      item.aliases.includes(target),
    ) ?? null
  );
}

function safePayload(value, maxCharacters, { write = false } = {}) {
  const payload = withoutTrailingSeparator(value);
  if (
    !payload ||
    payload.length > maxCharacters ||
    !/[\p{L}\p{N}]/u.test(payload)
  ) {
    return "";
  }
  if (
    write &&
    (UNSAFE_WRITE_SYNTAX.test(payload) ||
      SECOND_SENTENCE.test(payload) ||
      SECOND_WRITE_ACTION.test(payload) ||
      QUOTE_CHARACTERS.test(payload))
  ) {
    return "";
  }
  return payload;
}

function padTwo(value) {
  return String(value).padStart(2, "0");
}

function validCivilDate(year, month, day, hour, minute) {
  if (
    year < 2000 ||
    year > 2100 ||
    month < 1 ||
    month > 12 ||
    day < 1 ||
    day > 31 ||
    hour < 0 ||
    hour > 23 ||
    minute < 0 ||
    minute > 59
  ) {
    return false;
  }
  const date = new Date(Date.UTC(year, month - 1, day, hour, minute));
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day &&
    date.getUTCHours() === hour &&
    date.getUTCMinutes() === minute
  );
}

function calendarRequest(value) {
  const payload = withoutTrailingSeparator(value);
  if (
    !payload ||
    payload.length > VOICE_COMMAND_LIMITS.transcriptCharacters ||
    UNSAFE_WRITE_SYNTAX.test(payload) ||
    SECOND_SENTENCE.test(payload) ||
    SECOND_WRITE_ACTION.test(payload) ||
    QUOTE_CHARACTERS.test(payload)
  ) {
    return null;
  }
  const match = CALENDAR_WORD_DATE.exec(payload) ??
    CALENDAR_NUMERIC_DATE.exec(payload);
  if (!match?.groups) return null;
  const title = safePayload(
    match.groups.title,
    VOICE_COMMAND_LIMITS.calendarTitleCharacters,
    { write: true },
  );
  const year = Number(match.groups.year);
  const month = Number(match.groups.month);
  const day = Number(match.groups.day);
  const hour = Number(match.groups.hour);
  const minute = Number(
    match.groups.minute ?? match.groups.minuteWords ?? "0",
  );
  if (!title || !validCivilDate(year, month, day, hour, minute)) return null;
  return Object.freeze({
    startAt:
      `${year}-${padTwo(month)}-${padTwo(day)}T` +
      `${padTwo(hour)}:${padTwo(minute)}:00+07:00`,
    title,
  });
}

export function stripVoiceWakePhrase(value) {
  const text = spokenText(value);
  const normalized = comparable(text);
  for (const wakePhrase of VOICE_WAKE_PHRASES) {
    if (normalized === wakePhrase) {
      return Object.freeze({ matched: true, commandText: "" });
    }
    if (!normalized.startsWith(wakePhrase)) continue;
    const boundary = normalized.charAt(wakePhrase.length);
    if (boundary && !/[\s,.;:!?—–-]/u.test(boundary)) continue;
    return Object.freeze({
      matched: true,
      commandText: text
        .slice(wakePhrase.length)
        .replace(LEADING_SEPARATOR, "")
        .trim(),
    });
  }
  return Object.freeze({ matched: false, commandText: "" });
}

export function parseVoiceCommandBody(value) {
  const commandText = spokenText(value);
  if (!commandText) {
    return Object.freeze({ kind: "unrecognized", reason: "empty_command" });
  }
  if (commandText.length > VOICE_COMMAND_LIMITS.transcriptCharacters) {
    return Object.freeze({ kind: "unrecognized", reason: "too_long" });
  }
  const exact = comparable(withoutTrailingSeparator(commandText));
  if (VOICE_EXACT_COMMANDS.stopListening.includes(exact)) {
    return Object.freeze({ kind: "command", type: "stop_listening" });
  }
  if (VOICE_EXACT_COMMANDS.startFocus.includes(exact)) {
    return Object.freeze({ kind: "command", type: "start_focus" });
  }

  const navigation = prefixedPayload(
    commandText,
    VOICE_COMMAND_PREFIXES.navigate,
  );
  if (navigation !== null) {
    const target = navigationTarget(navigation);
    return target
      ? Object.freeze({
          kind: "command",
          type: "navigate",
          panel: target.panel,
          panelLabel: target.label,
        })
      : Object.freeze({
          kind: "unrecognized",
          reason: "unknown_navigation_target",
        });
  }

  const todoPayload = prefixedPayload(
    commandText,
    VOICE_COMMAND_PREFIXES.addTodo,
  );
  if (todoPayload !== null) {
    const title = safePayload(
      todoPayload,
      VOICE_COMMAND_LIMITS.todoTitleCharacters,
      { write: true },
    );
    return title
      ? Object.freeze({ kind: "command", type: "add_todo", title })
      : Object.freeze({ kind: "unrecognized", reason: "invalid_todo_title" });
  }

  const calendarPayload = prefixedPayload(
    commandText,
    VOICE_COMMAND_PREFIXES.addCalendar,
  );
  if (calendarPayload !== null) {
    const request = calendarRequest(calendarPayload);
    return request
      ? Object.freeze({
          kind: "command",
          type: "add_calendar_event",
          ...request,
        })
      : Object.freeze({
          kind: "unrecognized",
          reason: "invalid_calendar_request",
        });
  }

  const researchPayload = prefixedPayload(
    commandText,
    VOICE_COMMAND_PREFIXES.research,
  );
  if (researchPayload !== null) {
    const topic = safePayload(
      researchPayload,
      VOICE_COMMAND_LIMITS.researchTopicCharacters,
    );
    return topic
      ? Object.freeze({ kind: "command", type: "research_draft", topic })
      : Object.freeze({
          kind: "unrecognized",
          reason: "invalid_research_topic",
        });
  }

  return Object.freeze({ kind: "unrecognized", reason: "unknown_command" });
}

export function parseVoiceCommandTranscript(value) {
  const text = spokenText(value);
  if (!text || text.length > VOICE_COMMAND_LIMITS.transcriptCharacters) {
    return Object.freeze({ kind: "ignored", reason: "no_wake_phrase" });
  }
  const wake = stripVoiceWakePhrase(text);
  if (!wake.matched) {
    return Object.freeze({ kind: "ignored", reason: "no_wake_phrase" });
  }
  if (!wake.commandText) return Object.freeze({ kind: "wake_only" });
  return parseVoiceCommandBody(wake.commandText);
}
