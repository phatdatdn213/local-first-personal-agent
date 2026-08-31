export const VOICE_WAKE_PHRASES = Object.freeze(["trợ lý"]);

export const VOICE_COMMAND_LIMITS = Object.freeze({
  calendarTitleCharacters: 200,
  dialogueReplyCharacters: 80,
  researchTopicCharacters: 400,
  todoTitleCharacters: 256,
  transcriptCharacters: 1_000,
  wakeWindowMilliseconds: 8_000,
});

export const VOICE_COMMAND_PREFIXES = Object.freeze({
  addCalendar: Object.freeze([
    "thêm sự kiện",
    "tạo sự kiện",
    "thêm lịch",
    "lên lịch",
  ]),
  addTodo: Object.freeze([
    "thêm việc cần làm",
    "tạo việc cần làm",
    "thêm todo",
    "tạo todo",
    "thêm việc",
  ]),
  navigate: Object.freeze(["mở", "chuyển sang", "đi tới"]),
  research: Object.freeze(["nghiên cứu về", "nghiên cứu"]),
});

export const VOICE_EXACT_COMMANDS = Object.freeze({
  startFocus: Object.freeze([
    "bắt đầu tập trung",
    "bắt đầu pomodoro",
    "chạy pomodoro",
  ]),
  stopListening: Object.freeze([
    "dừng nghe",
    "ngừng nghe",
    "tắt lệnh giọng nói",
    "dừng trợ lý",
  ]),
});

export const VOICE_NAVIGATION_TARGETS = Object.freeze([
  Object.freeze({
    panel: "today",
    label: "Hôm nay",
    aliases: Object.freeze(["hôm nay", "tổng quan"]),
  }),
  Object.freeze({
    panel: "chat",
    label: "Chat",
    aliases: Object.freeze(["chat", "trò chuyện"]),
  }),
  Object.freeze({
    panel: "todos",
    label: "Việc cần làm",
    aliases: Object.freeze([
      "việc cần làm",
      "todo",
      "todos",
      "công việc",
    ]),
  }),
  Object.freeze({
    panel: "pomodoro",
    label: "Tập trung",
    aliases: Object.freeze(["tập trung", "pomodoro"]),
  }),
  Object.freeze({
    panel: "calendar",
    label: "Lịch & nhắc",
    aliases: Object.freeze(["lịch", "lịch và nhắc", "nhắc lịch"]),
  }),
  Object.freeze({
    panel: "morning-briefings",
    label: "Bản tin sáng",
    aliases: Object.freeze(["bản tin sáng", "bản tin"]),
  }),
  Object.freeze({
    panel: "memories",
    label: "Ký ức",
    aliases: Object.freeze(["ký ức", "bộ nhớ"]),
  }),
  Object.freeze({
    panel: "research-library",
    label: "Kho nghiên cứu",
    aliases: Object.freeze(["kho nghiên cứu", "nghiên cứu đã lưu"]),
  }),
  Object.freeze({
    panel: "notes",
    label: "Ghi chú & ý tưởng",
    aliases: Object.freeze(["ghi chú", "ý tưởng", "ghi chú và ý tưởng"]),
  }),
  Object.freeze({
    panel: "cloud-handoff",
    label: "AI chuyên gia",
    aliases: Object.freeze(["ai chuyên gia", "ai bên ngoài", "ai ngoài"]),
  }),
  Object.freeze({
    panel: "profile",
    label: "Hồ sơ",
    aliases: Object.freeze(["hồ sơ", "thông tin cá nhân"]),
  }),
]);
