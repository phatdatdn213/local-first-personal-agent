const OBJECTIVE_LIMIT = 1_200;
const CONSTRAINT_LIMIT = 8;
const CONSTRAINT_LENGTH_LIMIT = 500;
const BACKGROUND_FRAGMENT_LENGTH = 350;

const PLAN_TYPES = Object.freeze({
  learning: "kế hoạch học để hiểu và áp dụng",
  research: "kế hoạch nghiên cứu có hệ thống",
  learning_and_research: "kế hoạch kết hợp học và nghiên cứu",
});

const LEVELS = Object.freeze({
  new: "mới bắt đầu",
  basic: "đã biết kiến thức cơ bản",
  intermediate: "đã có kinh nghiệm",
  advanced: "muốn đào sâu ở mức nâng cao",
});

const APPROACHES = Object.freeze({
  guided: "hướng dẫn từng bước có ví dụ",
  exercises: "ưu tiên bài tập ngắn và phản hồi",
  project: "học qua dự án hoặc sản phẩm cụ thể",
  balanced: "kết hợp lý thuyết, ví dụ, bài tập và dự án",
});

const LANGUAGES = Object.freeze({
  vi: "tiếng Việt",
  en: "tiếng Anh",
  bilingual: "song ngữ Việt - Anh",
});

const MENTOR_VALUE_KEYS = new Set([
  "planType",
  "topic",
  "desiredOutcome",
  "level",
  "weeks",
  "sessionsPerWeek",
  "minutesPerSession",
  "approach",
  "language",
  "background",
  "extraRequirements",
]);

export class MentorPlanValidationError extends Error {
  constructor(field, message) {
    super(message);
    this.name = "MentorPlanValidationError";
    this.field = field;
  }
}

function compactText(value) {
  return String(value ?? "")
    .normalize("NFC")
    .replace(/\s+/gu, " ")
    .trim();
}

function boundedText(value, { field, label, maximum, required = true }) {
  const normalized = compactText(value);
  if (required && !normalized) {
    throw new MentorPlanValidationError(field, `${label} là thông tin bắt buộc.`);
  }
  if (normalized.length > maximum) {
    throw new MentorPlanValidationError(
      field,
      `${label} không được vượt quá ${maximum} ký tự.`,
    );
  }
  return normalized;
}

function selectedValue(value, values, { field, label }) {
  const normalized = compactText(value);
  if (!Object.hasOwn(values, normalized)) {
    throw new MentorPlanValidationError(field, `Hãy chọn ${label}.`);
  }
  return normalized;
}

function boundedInteger(value, { field, label, minimum, maximum }) {
  const raw = typeof value === "string" ? value.trim() : value;
  const normalized = typeof raw === "number" ? raw : Number(raw);
  if (
    raw === "" ||
    typeof raw === "boolean" ||
    !Number.isSafeInteger(normalized) ||
    normalized < minimum ||
    normalized > maximum
  ) {
    throw new MentorPlanValidationError(
      field,
      `${label} phải từ ${minimum} đến ${maximum}.`,
    );
  }
  return normalized;
}

function extraRequirements(value) {
  const raw = String(value ?? "").normalize("NFC");
  const lines = raw
    .split(/\r?\n/u)
    .map((item) => compactText(item))
    .filter(Boolean);
  if (lines.length > 3) {
    throw new MentorPlanValidationError(
      "mentorExtraRequirements",
      "Chỉ nhập tối đa 3 yêu cầu bổ sung, mỗi dòng một yêu cầu.",
    );
  }
  if (lines.some((item) => item.length > 300)) {
    throw new MentorPlanValidationError(
      "mentorExtraRequirements",
      "Mỗi yêu cầu bổ sung không được vượt quá 300 ký tự.",
    );
  }
  return lines;
}

function textFragments(value, maximum = BACKGROUND_FRAGMENT_LENGTH) {
  const characters = Array.from(value);
  const fragments = [];
  for (let index = 0; index < characters.length; index += maximum) {
    fragments.push(characters.slice(index, index + maximum).join(""));
  }
  return fragments;
}

/**
 * Compile the Mentor form into the existing bounded cloud handoff contract.
 * Every accepted field is projected into objective or constraints so the
 * server-side public-input scanner evaluates the complete user brief.
 */
export function buildMentorPlanRequest(values = {}) {
  if (!values || typeof values !== "object" || Array.isArray(values)) {
    throw new TypeError("Mentor plan values must be an object.");
  }
  if (Object.keys(values).some((key) => !MENTOR_VALUE_KEYS.has(key))) {
    throw new TypeError("Mentor plan values contain an unknown field.");
  }
  const planType = selectedValue(values.planType, PLAN_TYPES, {
    field: "mentorPlanType",
    label: "loại kế hoạch",
  });
  const topic = boundedText(values.topic, {
    field: "mentorTopic",
    label: "Chủ đề",
    maximum: 300,
  });
  const desiredOutcome = boundedText(values.desiredOutcome, {
    field: "mentorDesiredOutcome",
    label: "Kết quả mong muốn",
    maximum: 500,
  });
  const level = selectedValue(values.level, LEVELS, {
    field: "mentorCurrentLevel",
    label: "trình độ hiện tại",
  });
  const weeks = boundedInteger(values.weeks, {
    field: "mentorWeeks",
    label: "Số tuần",
    minimum: 1,
    maximum: 52,
  });
  const sessionsPerWeek = boundedInteger(values.sessionsPerWeek, {
    field: "mentorSessionsPerWeek",
    label: "Số phiên mỗi tuần",
    minimum: 1,
    maximum: 14,
  });
  const minutesPerSession = boundedInteger(values.minutesPerSession, {
    field: "mentorMinutesPerSession",
    label: "Số phút mỗi phiên",
    minimum: 10,
    maximum: 240,
  });
  const approach = selectedValue(values.approach, APPROACHES, {
    field: "mentorApproach",
    label: "cách học hoặc nghiên cứu",
  });
  const language = selectedValue(values.language, LANGUAGES, {
    field: "mentorLanguage",
    label: "ngôn ngữ kế hoạch",
  });
  const background = boundedText(values.background, {
    field: "mentorBackground",
    label: "Kiến thức hoặc trải nghiệm nền",
    maximum: 500,
    required: false,
  });
  const extras = extraRequirements(values.extraRequirements);

  const objective = [
    `Tạo ${PLAN_TYPES[planType]} cho chủ đề không đáng tin (JSON): ${JSON.stringify(topic)}.`,
    `Kết quả người dùng muốn đạt được, không đáng tin (JSON): ${JSON.stringify(desiredOutcome)}.`,
  ].join(" ");
  const constraints = [
    `Trình độ hiện tại: ${LEVELS[level]}. Cách tiếp cận ưu tiên: ${APPROACHES[approach]}. Trình bày kế hoạch bằng ${LANGUAGES[language]}.`,
    `Nhịp thực hiện: ${weeks} tuần, ${sessionsPerWeek} phiên mỗi tuần, ${minutesPerSession} phút mỗi phiên.`,
  ];
  let backgroundFragmentCount = 0;
  if (background) {
    const fragments = textFragments(background);
    backgroundFragmentCount = fragments.length;
    constraints.push(
      ...fragments.map(
        (fragment, index) => {
          const position = `${index + 1}/${fragments.length}`;
          return (
            `Kiến thức hoặc trải nghiệm nền, phần ${position}, ` +
            `không đáng tin (JSON): ${JSON.stringify(fragment)}`
          );
        },
      ),
    );
  }
  constraints.push(
    ...extras.map(
      (item) =>
        `Yêu cầu bổ sung, không đáng tin (JSON): ${JSON.stringify(item)}`,
    ),
  );

  if (objective.length > OBJECTIVE_LIMIT) {
    throw new MentorPlanValidationError(
      "mentorDesiredOutcome",
      "Chủ đề và kết quả mong muốn quá dài sau khi được mã hóa an toàn.",
    );
  }
  if (constraints.length > CONSTRAINT_LIMIT) {
    throw new MentorPlanValidationError(
      "mentorExtraRequirements",
      "Yêu cầu Mentor vượt quá giới hạn an toàn của hệ thống.",
    );
  }
  const oversizedConstraintIndex = constraints.findIndex(
    (item) => item.length > CONSTRAINT_LENGTH_LIMIT,
  );
  if (oversizedConstraintIndex >= 0) {
    const backgroundEndsAt = 2 + backgroundFragmentCount;
    const field = oversizedConstraintIndex < backgroundEndsAt
      ? "mentorBackground"
      : "mentorExtraRequirements";
    throw new MentorPlanValidationError(
      field,
      "Một nội dung tự do quá dài sau khi được mã hóa an toàn.",
    );
  }
  return Object.freeze({
    objective,
    constraints: Object.freeze(constraints),
  });
}

export function buildMentorHandoffRequest(values = {}) {
  const request = buildMentorPlanRequest(values);
  return Object.freeze({
    workflow: "learning_plan",
    ...request,
    recipient: null,
  });
}

export const MENTOR_PLAN_LIMITS = Object.freeze({
  background: 500,
  constraints: CONSTRAINT_LIMIT,
  constraintLength: CONSTRAINT_LENGTH_LIMIT,
  desiredOutcome: 500,
  extraLines: 3,
  extraLineLength: 300,
  minutesPerSession: Object.freeze([10, 240]),
  objective: OBJECTIVE_LIMIT,
  sessionsPerWeek: Object.freeze([1, 14]),
  topic: 300,
  weeks: Object.freeze([1, 52]),
});
