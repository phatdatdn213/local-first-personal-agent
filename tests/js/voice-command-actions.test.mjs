import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const actions = await import(
  dataModule(
    await readFile(
      new URL(
        "../../src/interfaces/static/js/voice-command-execution.js",
        import.meta.url,
      ),
      "utf8",
    ),
  )
);

test("executes allowlisted navigation without calling the Agent", async () => {
  const calls = [];
  const execute = actions.createVoiceCommandExecutor({
    navigate(panel, options) {
      calls.push({ panel, options });
      return true;
    },
  });

  const result = await execute({
    kind: "command",
    panel: "calendar",
    panelLabel: "Lịch & nhắc",
    type: "navigate",
  });

  assert.deepEqual(calls, [
    { panel: "calendar", options: { focus: false } },
  ]);
  assert.deepEqual(result, {
    message: "Đã mở Lịch & nhắc.",
    ok: true,
  });
});

test("starts focus through the existing Pomodoro API", async () => {
  const panels = [];
  let starts = 0;
  const execute = actions.createVoiceCommandExecutor({
    navigate: (panel) => {
      panels.push(panel);
      return true;
    },
    startFocus: () => {
      starts += 1;
      return { started: true, reason: "started" };
    },
  });

  assert.deepEqual(
    await execute({ kind: "command", type: "start_focus" }),
    { message: "Đã bắt đầu phiên tập trung.", ok: true },
  );
  assert.deepEqual(panels, ["pomodoro"]);
  assert.equal(starts, 1);
});

test("stages one todo and one local calendar event for approval", async () => {
  const staged = [];
  const calendarApproval = Object.freeze({ decide: async () => ({}) });
  const todoApproval = Object.freeze({ decide: async () => ({}) });
  const execute = actions.createVoiceCommandExecutor({
    stageCalendarEvent: async (request) => {
      staged.push({ kind: "calendar", request });
      return {
        pendingApproval: true,
        pendingApprovalCreated: true,
        submitted: true,
        voiceApproval: calendarApproval,
      };
    },
    stageTodo: async (request) => {
      staged.push({ kind: "todo", request });
      return {
        pendingApproval: true,
        pendingApprovalCreated: true,
        submitted: true,
        voiceApproval: todoApproval,
      };
    },
  });

  assert.deepEqual(
    await execute({ kind: "command", title: "mua sữa", type: "add_todo" }),
    {
      dialogue: {
        approval: todoApproval,
        kind: "approval",
        prompt:
          "Tôi chuẩn bị thêm việc mua sữa vào việc cần làm. Bạn có cho phép lần này không?",
      },
      message:
        "Tôi chuẩn bị thêm việc mua sữa vào việc cần làm. Bạn có cho phép lần này không?",
      ok: true,
    },
  );
  assert.deepEqual(
    await execute({
      kind: "command",
      startAt: "2026-08-10T09:30:00+07:00",
      title: "họp nhóm",
      type: "add_calendar_event",
    }),
    {
      dialogue: {
        approval: calendarApproval,
        kind: "approval",
        prompt:
          "Tôi chuẩn bị thêm họp nhóm vào lịch local ngày 10/08/2026 lúc 09:30. Bạn có cho phép lần này không?",
      },
      message:
        "Tôi chuẩn bị thêm họp nhóm vào lịch local ngày 10/08/2026 lúc 09:30. Bạn có cho phép lần này không?",
      ok: true,
    },
  );
  assert.deepEqual(staged, [
    { kind: "todo", request: { title: "mua sữa" } },
    {
      kind: "calendar",
      request: {
        startAt: "2026-08-10T09:30:00+07:00",
        title: "họp nhóm",
      },
    },
  ]);
});

test("opens a research draft without submitting it", async () => {
  const calls = [];
  const execute = actions.createVoiceCommandExecutor({
    navigate(panel, options) {
      calls.push({ panel, options });
      return true;
    },
    prefillResearchDraft(topic) {
      calls.push({ topic });
      return { prepared: true };
    },
  });

  assert.deepEqual(
    await execute({
      kind: "command",
      topic: "học tiếng Anh",
      type: "research_draft",
    }),
    {
      message:
        "Đã điền chủ đề nghiên cứu. Hãy bổ sung yêu cầu và xác nhận trước khi tạo prompt.",
      ok: true,
    },
  );
  assert.deepEqual(calls, [
    { panel: "cloud-handoff", options: { focus: false } },
    { topic: "học tiếng Anh" },
  ]);
});

test("write staging fails closed when no approval was created", async () => {
  const execute = actions.createVoiceCommandExecutor({
    stageTodo: async () => ({
      pendingApproval: true,
      pendingApprovalCreated: false,
      submitted: true,
    }),
  });
  assert.deepEqual(
    await execute({ kind: "command", title: "mua sữa", type: "add_todo" }),
    {
      message:
        "Chưa thể chuẩn bị việc cần làm; chưa có dữ liệu nào bị thay đổi.",
      ok: false,
    },
  );
});

test("write staging fails closed without a bound voice approval handle", async () => {
  const execute = actions.createVoiceCommandExecutor({
    stageTodo: async () => ({
      pendingApprovalCreated: true,
      submitted: true,
      voiceApproval: null,
    }),
  });

  const result = await execute({
    kind: "command",
    title: "mua sữa",
    type: "add_todo",
  });

  assert.equal(result.ok, false);
  assert.match(result.message, /gắn yêu cầu giọng nói/u);
  assert.equal("dialogue" in result, false);
});

test("calendar staging rejects a non-canonical local time before submission", async () => {
  let staged = false;
  const execute = actions.createVoiceCommandExecutor({
    stageCalendarEvent: async () => {
      staged = true;
      return { submitted: true };
    },
  });

  const result = await execute({
    kind: "command",
    startAt: "ngày mai",
    title: "họp nhóm",
    type: "add_calendar_event",
  });

  assert.equal(result.ok, false);
  assert.match(result.message, /Thời gian sự kiện không hợp lệ/u);
  assert.equal(staged, false);
});

test("stop and unknown commands fail closed", async () => {
  const execute = actions.createVoiceCommandExecutor();
  assert.deepEqual(
    await execute({ kind: "command", type: "stop_listening" }),
    {
      message: "Đã tắt chế độ nghe lệnh.",
      ok: true,
      stopListening: true,
    },
  );
  assert.deepEqual(
    await execute({ kind: "command", type: "delete_everything" }),
    { message: "Lệnh này chưa được hỗ trợ.", ok: false },
  );
});
