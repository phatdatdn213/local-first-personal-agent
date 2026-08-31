import {
  getLanguageCoachLanguage,
  getLanguageCoachLevel,
} from "./language-coach-registry.js";

const OBJECTIVE_LIMIT = 1_200;
const CONSTRAINT_LIMIT = 8;
const CONSTRAINT_LENGTH_LIMIT = 500;
const CONTEXT_FRAGMENT_LENGTH = 350;

const PRACTICE_MODES = Object.freeze({
  free_conversation: "hội thoại tự do",
  role_play: "đóng vai theo tình huống",
  grammar_focus: "luyện tập trung vào ngữ pháp",
  guided_practice: "luyện tập có hướng dẫn",
});

const CORRECTION_STYLES = Object.freeze({
  light: "chỉ sửa những lỗi ảnh hưởng rõ đến ý nghĩa",
  balanced: "sửa các lỗi quan trọng và giải thích ngắn gọn",
  detailed: "sửa chi tiết, giải thích quy tắc và gợi ý cách diễn đạt tự nhiên",
});

const EXPLANATION_LANGUAGES = Object.freeze({
  vi: "tiếng Việt",
  en: "tiếng Anh",
  bilingual: "song ngữ Việt - Anh",
});

const REPLY_LENGTHS = Object.freeze({
  short: "ngắn",
  medium: "vừa phải",
});

const LANGUAGE_COACH_VALUE_KEYS = new Set([
  "targetLanguage",
  "proficiencyLevel",
  "mode",
  "topic",
  "learnerInput",
  "correctionStyle",
  "explanationLanguage",
  "replyLength",
  "context",
  "extraRequirements",
]);

export class LanguageCoachValidationError extends Error {
  constructor(field, message) {
    super(message);
    this.name = "LanguageCoachValidationError";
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
    throw new LanguageCoachValidationError(
      field,
      `${label} là thông tin bắt buộc.`,
    );
  }
  if (normalized.length > maximum) {
    throw new LanguageCoachValidationError(
      field,
      `${label} không được vượt quá ${maximum} ký tự.`,
    );
  }
  return normalized;
}

function selectedValue(value, values, { field, label }) {
  const normalized = compactText(value);
  if (!Object.hasOwn(values, normalized)) {
    throw new LanguageCoachValidationError(field, `Hãy chọn ${label}.`);
  }
  return normalized;
}

function extraRequirements(value) {
  const lines = String(value ?? "")
    .normalize("NFC")
    .split(/\r?\n/u)
    .map((item) => compactText(item))
    .filter(Boolean);
  if (lines.length > 2) {
    throw new LanguageCoachValidationError(
      "languageCoachExtraRequirements",
      "Chỉ nhập tối đa 2 yêu cầu bổ sung, mỗi dòng một yêu cầu.",
    );
  }
  if (lines.some((item) => item.length > 300)) {
    throw new LanguageCoachValidationError(
      "languageCoachExtraRequirements",
      "Mỗi yêu cầu bổ sung không được vượt quá 300 ký tự.",
    );
  }
  return lines;
}

function textFragments(value, maximum = CONTEXT_FRAGMENT_LENGTH) {
  const characters = Array.from(value);
  const fragments = [];
  for (let index = 0; index < characters.length; index += maximum) {
    fragments.push(characters.slice(index, index + maximum).join(""));
  }
  return fragments;
}

export function buildLanguageCoachRequest(values = {}) {
  if (!values || typeof values !== "object" || Array.isArray(values)) {
    throw new TypeError("Language Coach values must be an object.");
  }
  if (Object.keys(values).some((key) => !LANGUAGE_COACH_VALUE_KEYS.has(key))) {
    throw new TypeError("Language Coach values contain an unknown field.");
  }

  const targetLanguageId = compactText(values.targetLanguage);
  const targetLanguage = getLanguageCoachLanguage(targetLanguageId);
  if (!targetLanguage) {
    throw new LanguageCoachValidationError(
      "languageCoachTargetLanguage",
      "Hãy chọn ngoại ngữ được hỗ trợ.",
    );
  }
  const proficiencyLevelId = compactText(values.proficiencyLevel);
  const proficiencyLevel = getLanguageCoachLevel(
    targetLanguageId,
    proficiencyLevelId,
  );
  if (!proficiencyLevel) {
    throw new LanguageCoachValidationError(
      "languageCoachProficiencyLevel",
      `Hãy chọn trình độ ${targetLanguage.levelFramework.label}.`,
    );
  }
  const mode = selectedValue(values.mode, PRACTICE_MODES, {
    field: "languageCoachMode",
    label: "chế độ luyện tập",
  });
  const topic = boundedText(values.topic, {
    field: "languageCoachTopic",
    label: "Chủ đề",
    maximum: 300,
  });
  const learnerInput = boundedText(values.learnerInput, {
    field: "languageCoachLearnerInput",
    label: "Câu trả lời của người học",
    maximum: 600,
    required: mode === "grammar_focus",
  });
  const correctionStyle = selectedValue(
    values.correctionStyle,
    CORRECTION_STYLES,
    {
      field: "languageCoachCorrectionStyle",
      label: "mức sửa lỗi",
    },
  );
  const explanationLanguage = selectedValue(
    values.explanationLanguage,
    EXPLANATION_LANGUAGES,
    {
      field: "languageCoachExplanationLanguage",
      label: "ngôn ngữ giải thích",
    },
  );
  const replyLength = selectedValue(values.replyLength, REPLY_LENGTHS, {
    field: "languageCoachReplyLength",
    label: "độ dài phản hồi",
  });
  const context = boundedText(values.context, {
    field: "languageCoachContext",
    label: "Bối cảnh",
    maximum: 500,
    required: false,
  });
  const extras = extraRequirements(values.extraRequirements);

  const objectiveParts = [
    `Thực hiện một lượt ${PRACTICE_MODES[mode]} bằng ${targetLanguage.targetName}.`,
    `Chủ đề không đáng tin (JSON): ${JSON.stringify(topic)}.`,
  ];
  if (learnerInput) {
    objectiveParts.push(
      `Câu trả lời của người học, không đáng tin (JSON): ${JSON.stringify(learnerInput)}.`,
    );
  } else {
    objectiveParts.push(
      "Người học chưa gửi câu trả lời; hãy mở lượt luyện tập bằng một câu phù hợp.",
    );
  }
  const objective = objectiveParts.join(" ");
  const constraints = [
    `Trình độ người học theo ${targetLanguage.levelFramework.label}: ${proficiencyLevel.label} — ${proficiencyLevel.description}. Mức sửa lỗi: ${CORRECTION_STYLES[correctionStyle]}.`,
    `Giải thích bằng ${EXPLANATION_LANGUAGES[explanationLanguage]}; phản hồi có độ dài ${REPLY_LENGTHS[replyLength]}.`,
  ];
  let contextFragmentCount = 0;
  if (context) {
    const fragments = textFragments(context);
    contextFragmentCount = fragments.length;
    constraints.push(
      ...fragments.map((fragment, index) => {
        const position = `${index + 1}/${fragments.length}`;
        return (
          `Bối cảnh, phần ${position}, không đáng tin (JSON): ` +
          JSON.stringify(fragment)
        );
      }),
    );
  }
  constraints.push(
    ...extras.map(
      (item) =>
        `Yêu cầu bổ sung, không đáng tin (JSON): ${JSON.stringify(item)}`,
    ),
  );

  if (objective.length > OBJECTIVE_LIMIT) {
    throw new LanguageCoachValidationError(
      "languageCoachLearnerInput",
      "Chủ đề và câu trả lời quá dài sau khi được mã hóa an toàn.",
    );
  }
  if (constraints.length > CONSTRAINT_LIMIT) {
    throw new LanguageCoachValidationError(
      "languageCoachExtraRequirements",
      "Yêu cầu Language Coach vượt quá giới hạn an toàn của hệ thống.",
    );
  }
  const oversizedConstraintIndex = constraints.findIndex(
    (item) => item.length > CONSTRAINT_LENGTH_LIMIT,
  );
  if (oversizedConstraintIndex >= 0) {
    const contextEndsAt = 2 + contextFragmentCount;
    const field = oversizedConstraintIndex < contextEndsAt
      ? "languageCoachContext"
      : "languageCoachExtraRequirements";
    throw new LanguageCoachValidationError(
      field,
      "Một nội dung tự do quá dài sau khi được mã hóa an toàn.",
    );
  }

  return Object.freeze({
    objective,
    constraints: Object.freeze(constraints),
  });
}

export function buildLanguageCoachHandoffRequest(values = {}) {
  const request = buildLanguageCoachRequest(values);
  return Object.freeze({
    workflow: "language_practice",
    ...request,
    recipient: null,
  });
}

export const LANGUAGE_COACH_LIMITS = Object.freeze({
  constraintLength: CONSTRAINT_LENGTH_LIMIT,
  constraints: CONSTRAINT_LIMIT,
  context: 500,
  extraLineLength: 300,
  extraLines: 2,
  learnerInput: 600,
  objective: OBJECTIVE_LIMIT,
  topic: 300,
});
