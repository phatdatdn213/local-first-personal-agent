function unavailableResult(message) {
  return Object.freeze({ ok: false, message });
}

function successfulResult(message, extra = {}) {
  return Object.freeze({ ok: true, message, ...extra });
}

async function stageResult(stage, payload) {
  try {
    return await stage(payload);
  } catch (_) {
    return null;
  }
}

function approvalDialogueResult({ approval, prompt }) {
  if (typeof approval?.decide !== "function") {
    return unavailableResult(
      "Chưa thể gắn yêu cầu giọng nói với đúng hành động chờ duyệt; chưa có dữ liệu nào bị thay đổi.",
    );
  }
  return successfulResult(prompt, {
    dialogue: Object.freeze({ approval, kind: "approval", prompt }),
  });
}

function focusResult(result) {
  if (result?.started) return successfulResult("Đã bắt đầu phiên tập trung.");
  const messages = {
    auto_run_active: "Chuỗi tập trung tự động đang chạy.",
    break_ready: "Pomodoro đang chờ phiên nghỉ; hãy xử lý phiên nghỉ trên màn hình.",
    break_running: "Phiên nghỉ đang chạy.",
    focus_running: "Phiên tập trung đang chạy.",
    not_initialized: "Pomodoro chưa sẵn sàng.",
    phase_completed: "Pomodoro vừa chuyển giai đoạn; hãy kiểm tra trạng thái trên màn hình.",
  };
  return unavailableResult(
    messages[result?.reason] ?? "Chưa thể bắt đầu phiên tập trung.",
  );
}

function localCalendarTimeLabel(value) {
  const match =
    /^(?<year>[0-9]{4})-(?<month>[0-9]{2})-(?<day>[0-9]{2})T(?<hour>[0-9]{2}):(?<minute>[0-9]{2}):00\+07:00$/u.exec(
      String(value ?? ""),
    );
  if (!match?.groups) return "";
  return `${match.groups.day}/${match.groups.month}/${match.groups.year} lúc ${match.groups.hour}:${match.groups.minute}`;
}

export function createVoiceCommandExecutor({
  navigate = () => false,
  prefillResearchDraft = () => ({ prepared: false }),
  stageCalendarEvent = async () => ({ submitted: false }),
  stageTodo = async () => ({ submitted: false }),
  startFocus = () => ({ started: false, reason: "not_initialized" }),
} = {}) {
  return async function executeVoiceCommand(command) {
    if (!command || command.kind !== "command") {
      return unavailableResult("Lệnh giọng nói không hợp lệ.");
    }
    if (command.type === "navigate") {
      const opened = navigate(command.panel, { focus: false });
      return opened
        ? successfulResult(`Đã mở ${command.panelLabel}.`)
        : unavailableResult("Không thể mở mục được yêu cầu.");
    }
    if (command.type === "start_focus") {
      navigate("pomodoro", { focus: false });
      return focusResult(startFocus());
    }
    if (command.type === "add_todo") {
      const result = await stageResult(stageTodo, { title: command.title });
      return result?.submitted === true && result?.pendingApprovalCreated === true
        ? approvalDialogueResult({
            approval: result.voiceApproval,
            prompt: `Tôi chuẩn bị thêm việc ${command.title} vào việc cần làm. Bạn có cho phép lần này không?`,
          })
        : unavailableResult("Chưa thể chuẩn bị việc cần làm; chưa có dữ liệu nào bị thay đổi.");
    }
    if (command.type === "add_calendar_event") {
      const timeLabel = localCalendarTimeLabel(command.startAt);
      if (!timeLabel) {
        return unavailableResult("Thời gian sự kiện không hợp lệ; chưa có dữ liệu nào bị thay đổi.");
      }
      const result = await stageResult(stageCalendarEvent, {
        startAt: command.startAt,
        title: command.title,
      });
      return result?.submitted === true && result?.pendingApprovalCreated === true
        ? approvalDialogueResult({
            approval: result.voiceApproval,
            prompt: `Tôi chuẩn bị thêm ${command.title} vào lịch local ngày ${timeLabel}. Bạn có cho phép lần này không?`,
          })
        : unavailableResult("Chưa thể chuẩn bị sự kiện; chưa có dữ liệu nào bị thay đổi.");
    }
    if (command.type === "research_draft") {
      const opened = navigate("cloud-handoff", { focus: false });
      let result = { prepared: false };
      if (opened) {
        try {
          result = prefillResearchDraft(command.topic);
        } catch (_) {
          result = { prepared: false };
        }
      }
      return result?.prepared === true
        ? successfulResult("Đã điền chủ đề nghiên cứu. Hãy bổ sung yêu cầu và xác nhận trước khi tạo prompt.")
        : unavailableResult("Chưa thể mở bản nháp nghiên cứu; không có dữ liệu nào được gửi.");
    }
    if (command.type === "stop_listening") {
      return successfulResult("Đã tắt chế độ nghe lệnh.", { stopListening: true });
    }
    return unavailableResult("Lệnh này chưa được hỗ trợ.");
  };
}
