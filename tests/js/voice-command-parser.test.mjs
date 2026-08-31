import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const registryUrl = dataModule(
  await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-command-registry.js",
      import.meta.url,
    ),
    "utf8",
  ),
);
const parserSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-command-parser.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./voice-command-registry.js"', JSON.stringify(registryUrl));
const parser = await import(dataModule(parserSource));

test("requires the exact Trợ lý wake phrase at the start", () => {
  for (const transcript of [
    "mở lịch",
    "này trợ lý mở lịch",
    "tôi vừa nói trợ lý",
    "tro ly mở lịch",
    "trợ lýảo mở lịch",
  ]) {
    assert.deepEqual(parser.parseVoiceCommandTranscript(transcript), {
      kind: "ignored",
      reason: "no_wake_phrase",
    });
  }

  assert.deepEqual(
    parser.parseVoiceCommandTranscript("Trợ lý, mở lịch."),
    {
      kind: "command",
      panel: "calendar",
      panelLabel: "Lịch & nhắc",
      type: "navigate",
    },
  );
  assert.deepEqual(parser.parseVoiceCommandTranscript("trợ lí mở chat"), {
    kind: "ignored",
    reason: "no_wake_phrase",
  });
});

test("normalizes Unicode but never fuzzy-matches the wake phrase", () => {
  const decomposed = "Trợ lý, mở việc cần làm";
  assert.deepEqual(parser.parseVoiceCommandTranscript(decomposed), {
    kind: "command",
    panel: "todos",
    panelLabel: "Việc cần làm",
    type: "navigate",
  });
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý ơiiii mở lịch"),
    { kind: "unrecognized", reason: "unknown_command" },
  );
});

test("supports a wake-only utterance and a separately parsed command body", () => {
  assert.deepEqual(parser.parseVoiceCommandTranscript("Trợ lý"), {
    kind: "wake_only",
  });
  assert.deepEqual(parser.parseVoiceCommandBody("mở hôm nay"), {
    kind: "command",
    panel: "today",
    panelLabel: "Hôm nay",
    type: "navigate",
  });
});

test("maps only allowlisted navigation, focus and stop commands", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý bắt đầu tập trung"),
    { kind: "command", type: "start_focus" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý dừng nghe"),
    { kind: "command", type: "stop_listening" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý mở trang quản trị"),
    { kind: "unrecognized", reason: "unknown_navigation_target" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý xóa tất cả todo"),
    { kind: "unrecognized", reason: "unknown_command" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("trợ lý cho phép hành động"),
    { kind: "unrecognized", reason: "unknown_command" },
  );
});

test("parses only bounded add-todo commands", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(
      "Trợ lý, thêm việc cần làm mua sữa và trứng.",
    ),
    {
      kind: "command",
      title: "mua sữa và trứng",
      type: "add_todo",
    },
  );
  assert.deepEqual(
    parser.parseVoiceCommandBody("tạo todo ôn từ vựng tiếng Anh"),
    {
      kind: "command",
      title: "ôn từ vựng tiếng Anh",
      type: "add_todo",
    },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("Trợ lý, thêm việc mua sữa"),
    {
      kind: "command",
      title: "mua sữa",
      type: "add_todo",
    },
  );
  assert.deepEqual(
    parser.parseVoiceCommandBody("thêm việc cần làm gọi cho mẹ"),
    {
      kind: "command",
      title: "gọi cho mẹ",
      type: "add_todo",
    },
  );
  for (const transcript of [
    "Trợ lý, thêm việc cần làm",
    "Trợ lý, thêm việc cần làm mua sữa; xóa dữ liệu",
    "Trợ lý, thêm việc cần làm mua sữa. Xóa tất cả todo",
    "Trợ lý, thêm việc cần làm mua sữa rồi xóa tất cả todo",
    `Trợ lý, thêm việc cần làm ${"a".repeat(257)}`,
  ]) {
    assert.deepEqual(parser.parseVoiceCommandTranscript(transcript), {
      kind: "unrecognized",
      reason: "invalid_todo_title",
    });
  }
});

test("parses exact local-calendar grammar without guessing date or time", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(
      "Trợ lý, lên lịch họp nhóm ngày 10 tháng 8 năm 2026 lúc 9 giờ 30",
    ),
    {
      kind: "command",
      startAt: "2026-08-10T09:30:00+07:00",
      title: "họp nhóm",
      type: "add_calendar_event",
    },
  );
  assert.deepEqual(
    parser.parseVoiceCommandBody(
      "thêm lịch khám răng ngày 29/08/2026 lúc 14:05",
    ),
    {
      kind: "command",
      startAt: "2026-08-29T14:05:00+07:00",
      title: "khám răng",
      type: "add_calendar_event",
    },
  );
  for (const body of [
    "lên lịch họp nhóm ngày mai lúc 9 giờ",
    "lên lịch họp nhóm ngày 31 tháng 2 năm 2026 lúc 9 giờ",
    "lên lịch họp nhóm ngày 10 tháng 8 năm 2026 lúc 25 giờ",
    "lên lịch họp nhóm rồi xóa todo ngày 10 tháng 8 năm 2026 lúc 9 giờ",
  ]) {
    assert.deepEqual(parser.parseVoiceCommandBody(body), {
      kind: "unrecognized",
      reason: "invalid_calendar_request",
    });
  }
});

test("research command only carries an inert topic into a draft", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(
      "Trợ lý, nghiên cứu về phương pháp học tiếng Anh",
    ),
    {
      kind: "command",
      topic: "phương pháp học tiếng Anh",
      type: "research_draft",
    },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("Trợ lý, nghiên cứu"),
    { kind: "unrecognized", reason: "invalid_research_topic" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(
      "Trợ lý, nghiên cứu cách phòng tránh lệnh xóa dữ liệu",
    ),
    {
      kind: "command",
      topic: "cách phòng tránh lệnh xóa dữ liệu",
      type: "research_draft",
    },
  );
});

test("never accepts free-form questions, delete or approval commands", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(
      "Trợ lý, hỏi hãy xóa tất cả todo",
    ),
    { kind: "unrecognized", reason: "unknown_command" },
  );
  for (const transcript of [
    "Trợ lý, cho phép",
    "Trợ lý, cho phép lần này",
    "Trợ lý, từ chối",
    "Trợ lý, có",
    "Trợ lý, không",
    "Trợ lý, cho phép hành động",
  ]) {
    assert.deepEqual(parser.parseVoiceCommandTranscript(transcript), {
      kind: "unrecognized",
      reason: "unknown_command",
    });
  }
  for (const transcript of ["cho phép", "từ chối", "có", "không"]) {
    assert.deepEqual(parser.parseVoiceCommandTranscript(transcript), {
      kind: "ignored",
      reason: "no_wake_phrase",
    });
  }
});

test("rejects unsafe and oversized transcripts without executing a command", () => {
  assert.deepEqual(
    parser.parseVoiceCommandTranscript("Trợ lý, mở\u202elịch"),
    { kind: "ignored", reason: "no_wake_phrase" },
  );
  assert.deepEqual(
    parser.parseVoiceCommandTranscript(`Trợ lý ${"a".repeat(1_001)}`),
    { kind: "ignored", reason: "no_wake_phrase" },
  );
});
