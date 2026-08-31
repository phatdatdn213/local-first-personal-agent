import { getResearchIntent } from "./research-intent-registry.js";
import {
  createResearchFormState,
  validateResearchFormState,
} from "./research-form-state.js";

const OBJECTIVE_LIMIT = 1_200;
const CONSTRAINT_LIMIT = 8;
const CONSTRAINT_LENGTH_LIMIT = 500;

const OBJECTIVE_PREFIX = Object.freeze({
  understand: "Hiểu rõ chủ đề",
  learn_skill: "Tìm và kiểm chứng tài liệu để học kỹ năng hoặc chủ đề",
  learning_plan: "Nghiên cứu kiến thức nền để chuẩn bị lộ trình học",
  compare: "So sánh các lựa chọn liên quan đến",
  latest: "Tìm thông tin mới nhất về",
  fact_check: "Kiểm chứng nhận định liên quan đến",
  explore_perspectives: "Khám phá nhiều góc nhìn về",
  solve_problem: "Tìm hướng giải quyết cho vấn đề",
});

const KNOWLEDGE_TEXT = Object.freeze({
  new: "người mới bắt đầu",
  basic: "người đã biết kiến thức cơ bản",
  intermediate: "người đã có kinh nghiệm",
  advanced: "người muốn tìm hiểu chuyên sâu",
});

const OUTPUT_TEXT = Object.freeze({
  simple_explanation: "giải thích dễ hiểu",
  summary_with_sources: "tóm tắt có nguồn tham khảo",
  step_by_step: "hướng dẫn từng bước",
  lesson_and_exercises: "bài học kèm bài tập",
  comparison_table: "bảng so sánh",
  action_checklist: "checklist hành động",
  detailed_report: "báo cáo chuyên sâu",
});

const LANGUAGE_TEXT = Object.freeze({
  vi: "tiếng Việt",
  en: "tiếng Anh",
  bilingual: "song ngữ Việt - Anh",
});

const SOURCE_TEXT = Object.freeze({
  official: "nguồn chính thức",
  academic: "nghiên cứu học thuật",
  reputable: "nguồn uy tín và đa chiều",
  practical: "nguồn thực hành đáng tin cậy",
});

const VALUE_TEXT = Object.freeze({
  depth: Object.freeze({
    overview: "tổng quan nhanh",
    standard: "đủ để hiểu và áp dụng",
    in_depth: "đi sâu vào nguyên lý",
  }),
  timeCommitment: Object.freeze({
    "15_minutes_daily": "15 phút mỗi ngày",
    "30_minutes_daily": "30 phút mỗi ngày",
    "60_minutes_daily": "60 phút mỗi ngày",
    flexible: "thời gian linh hoạt",
  }),
  practiceMode: Object.freeze({
    guided: "hướng dẫn có ví dụ",
    exercises: "nhiều bài tập ngắn",
    project: "học qua dự án",
    balanced: "kết hợp lý thuyết, ví dụ và thực hành",
  }),
  duration: Object.freeze({
    "2_weeks": "2 tuần",
    "4_weeks": "4 tuần",
    "8_weeks": "8 tuần",
    "12_weeks": "12 tuần",
    "6_months": "6 tháng",
  }),
  timeRange: Object.freeze({
    "30_days": "30 ngày trước ngày tham chiếu",
    "3_months": "3 tháng trước ngày tham chiếu",
    "6_months": "6 tháng trước ngày tham chiếu",
    "12_months": "12 tháng trước ngày tham chiếu",
  }),
  evidenceStandard: Object.freeze({
    official: "xác nhận từ nguồn chính thức",
    academic: "nghiên cứu học thuật",
    balanced: "đối chiếu nhiều nguồn đáng tin cậy",
  }),
  perspectiveMode: Object.freeze({
    balanced: "cân bằng các quan điểm chính",
    scientific_cultural: "góc nhìn khoa học và văn hóa",
    historical_current: "góc nhìn lịch sử và hiện tại",
    supporting_opposing: "lập luận ủng hộ và phản biện",
  }),
});

export class ResearchFormValidationError extends Error {
  constructor(errors) {
    super(errors[0]?.message || "Yêu cầu nghiên cứu chưa hợp lệ.");
    this.name = "ResearchFormValidationError";
    this.errors = Object.freeze(errors.map((item) => Object.freeze({ ...item })));
  }
}

function compactText(value) {
  return String(value || "").trim().replace(/\s+/g, " ");
}

function choice(fieldId, value) {
  return VALUE_TEXT[fieldId]?.[value] || "";
}

function add(constraints, value) {
  const normalized = compactText(value);
  if (normalized) constraints.push(normalized);
}

function addIntentConstraints(intentId, values, constraints) {
  if (intentId === "understand") {
    add(constraints, values.focus && `Tập trung làm rõ: ${values.focus}`);
    add(constraints, `Mức độ chi tiết: ${choice("depth", values.depth)}`);
    if (values.includeExamples) add(constraints, "Kèm ví dụ thực tế, dễ liên hệ.");
    return;
  }
  if (intentId === "learn_skill") {
    add(constraints, `Kết quả thực hành mong muốn: ${values.targetOutcome}`);
    add(constraints, `Thời gian học: ${choice("timeCommitment", values.timeCommitment)}`);
    add(constraints, `Cách luyện tập: ${choice("practiceMode", values.practiceMode)}`);
    return;
  }
  if (intentId === "learning_plan") {
    add(constraints, `Kết quả cuối lộ trình: ${values.targetOutcome}`);
    add(constraints, `Thời gian học: ${choice("timeCommitment", values.timeCommitment)}`);
    add(constraints, `Thời lượng lộ trình: ${choice("duration", values.duration)}`);
    return;
  }
  if (intentId === "compare") {
    add(constraints, `Các lựa chọn cần so sánh: ${values.candidates}`);
    add(constraints, values.criteria && `Tiêu chí so sánh: ${values.criteria}`);
    add(
      constraints,
      values.recommendationContext &&
        `Hoàn cảnh để đưa ra khuyến nghị: ${values.recommendationContext}`,
    );
    return;
  }
  if (intentId === "latest") {
    add(constraints, `Chỉ xét thông tin trong ${choice("timeRange", values.timeRange)}.`);
    add(
      constraints,
      `Tìm tối đa ${values.resultCount} kết quả; trả ít hơn nếu thiếu nguồn đáng tin cậy.`,
    );
    if (values.includeMaturity) {
      add(constraints, "Phân biệt nội dung đã được sử dụng thực tế với nội dung còn thử nghiệm.");
    }
    return;
  }
  if (intentId === "fact_check") {
    add(constraints, `Nhận định cần kiểm chứng: ${values.claim}`);
    add(constraints, values.claimContext && `Bối cảnh của nhận định: ${values.claimContext}`);
    add(constraints, `Tiêu chuẩn bằng chứng: ${choice("evidenceStandard", values.evidenceStandard)}.`);
    return;
  }
  if (intentId === "explore_perspectives") {
    add(constraints, `Tổ chức nội dung theo ${choice("perspectiveMode", values.perspectiveMode)}.`);
    add(
      constraints,
      values.traditionOrRegion &&
        `Phạm vi truyền thống, trường phái hoặc khu vực: ${values.traditionOrRegion}`,
    );
    if (values.distinguishEvidence) {
      add(constraints, "Phân biệt rõ niềm tin, trải nghiệm cá nhân và bằng chứng nghiên cứu.");
    }
    return;
  }
  if (intentId === "solve_problem") {
    add(constraints, `Tình huống hiện tại: ${values.situation}`);
    add(constraints, `Kết quả mong muốn: ${values.desiredOutcome}`);
    add(
      constraints,
      values.practicalConstraints && `Giới hạn thực tế: ${values.practicalConstraints}`,
    );
    return;
  }
  throw new RangeError("Research intent is unsupported.");
}

function assertOutputLimits(objective, constraints) {
  if (!objective || objective.length > OBJECTIVE_LIMIT) {
    throw new RangeError("Research objective exceeds the supported limit.");
  }
  if (
    constraints.length > CONSTRAINT_LIMIT ||
    constraints.some((value) => !value || value.length > CONSTRAINT_LENGTH_LIMIT)
  ) {
    throw new RangeError("Research constraints exceed the supported limits.");
  }
}

export function buildResearchRequest(state) {
  const normalized = createResearchFormState(state);
  const validation = validateResearchFormState(normalized);
  if (!validation.valid) throw new ResearchFormValidationError(validation.errors);
  const intent = getResearchIntent(normalized.intent);
  const objective = `${OBJECTIVE_PREFIX[intent.id]}: ${compactText(normalized.topic)}.`;
  const constraints = [];
  add(
    constraints,
    `Trình bày phù hợp với ${KNOWLEDGE_TEXT[normalized.knowledgeLevel]}.`,
  );
  add(
    constraints,
    `Trình bày phần kết quả chính dưới dạng ${OUTPUT_TEXT[normalized.outputFormat]}.`,
  );
  if (normalized.language) {
    add(constraints, `Trả lời bằng ${LANGUAGE_TEXT[normalized.language]}.`);
  }
  if (normalized.sourcePriority) {
    add(constraints, `Ưu tiên ${SOURCE_TEXT[normalized.sourcePriority]}.`);
  }
  if (normalized.extraNote) {
    add(constraints, `Yêu cầu bổ sung: ${normalized.extraNote}`);
  }
  addIntentConstraints(intent.id, normalized.intentFields, constraints);
  assertOutputLimits(objective, constraints);
  return Object.freeze({ objective, constraints: Object.freeze(constraints) });
}

export function buildPublicResearchHandoffRequest(state) {
  const request = buildResearchRequest(state);
  return Object.freeze({
    workflow: "public_research",
    ...request,
    recipient: null,
  });
}

export const RESEARCH_REQUEST_LIMITS = Object.freeze({
  objective: OBJECTIVE_LIMIT,
  constraints: CONSTRAINT_LIMIT,
  constraintLength: CONSTRAINT_LENGTH_LIMIT,
});
