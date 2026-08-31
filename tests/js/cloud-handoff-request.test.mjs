import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function sourceFor(relativePath) {
  return readFile(new URL(relativePath, import.meta.url), "utf8");
}

function dataUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const registryUrl = dataUrl(
  await sourceFor("../../src/interfaces/static/js/research-intent-registry.js"),
);
const stateUrl = dataUrl(
  (
    await sourceFor("../../src/interfaces/static/js/research-form-state.js")
  ).replace("./research-intent-registry.js", registryUrl),
);
const builderUrl = dataUrl(
  (
    await sourceFor("../../src/interfaces/static/js/research-request-builder.js")
  )
    .replace("./research-intent-registry.js", registryUrl)
    .replace("./research-form-state.js", stateUrl),
);
const mentorUrl = dataUrl(
  await sourceFor("../../src/interfaces/static/js/mentor-plan-request.js"),
);
const languageRegistryUrl = dataUrl(
  await sourceFor(
    "../../src/interfaces/static/js/language-coach-registry.js",
  ),
);
const languageCoachUrl = dataUrl(
  (
    await sourceFor(
      "../../src/interfaces/static/js/language-coach-request.js",
    )
  ).replace("./language-coach-registry.js", languageRegistryUrl),
);
const emailDraftUrl = dataUrl(
  await sourceFor("../../src/interfaces/static/js/email-draft-request.js"),
);
const requestSource = (
  await sourceFor("../../src/interfaces/static/js/cloud-handoff-request.js")
)
  .replace("./research-request-builder.js", builderUrl)
  .replace("./mentor-plan-request.js", mentorUrl)
  .replace("./language-coach-request.js", languageCoachUrl)
  .replace("./email-draft-request.js", emailDraftUrl);
const requestModule = await import(dataUrl(requestSource));

function researchValues(overrides = {}) {
  return {
    topic: "Phân tích dữ liệu",
    intent: "learning_plan",
    knowledgeLevel: "basic",
    outputFormat: "step_by_step",
    language: "vi",
    sourcePriority: "academic",
    extraNote: "",
    intentFields: {
      targetOutcome: "Hoàn thành một dự án nhỏ",
      timeCommitment: "30_minutes_daily",
      duration: "8_weeks",
    },
    ...overrides,
  };
}

function mentorValues(overrides = {}) {
  return {
    planType: "learning",
    topic: "Giao tiếp tiếng Anh",
    desiredOutcome: "Tự tin trình bày một chủ đề trong năm phút",
    level: "basic",
    weeks: "6",
    sessionsPerWeek: "4",
    minutesPerSession: "30",
    approach: "balanced",
    language: "bilingual",
    background: "Đã học ngữ pháp cơ bản",
    extraRequirements: "Có bài luyện nói mỗi tuần",
    ...overrides,
  };
}

function languageCoachValues(overrides = {}) {
  return {
    targetLanguage: "en",
    proficiencyLevel: "a2",
    mode: "guided_practice",
    topic: "Hỏi đường khi đi du lịch",
    learnerInput: "Excuse me, how can I go to the station?",
    correctionStyle: "balanced",
    explanationLanguage: "vi",
    replyLength: "short",
    context: "Ưu tiên cách nói lịch sự.",
    extraRequirements: "Kết thúc bằng một câu hỏi mới",
    ...overrides,
  };
}

test("builds public research with the v2 execution API contract", () => {
  const value = requestModule.buildCloudHandoffRequest({
    workflow: "public_research",
    researchValues: researchValues(),
  });

  assert.deepEqual(Object.keys(value), [
    "workflow",
    "objective",
    "constraints",
    "recipient",
  ]);
  assert.equal(value.workflow, "public_research");
  assert.match(value.objective, /Phân tích dữ liệu/);
  assert.ok(value.constraints.length <= 8);
  assert.equal(value.recipient, null);
  assert.equal(Object.isFrozen(value), true);
  assert.equal(Object.isFrozen(value.constraints), true);
});

test("never forwards a recipient from an independent research request", () => {
  const value = requestModule.buildCloudHandoffRequest({
    workflow: "public_research",
    researchValues: researchValues(),
    emailRecipient: "Trường này không thuộc specialist nghiên cứu",
  });

  assert.equal(value.recipient, null);
});

test("builds an independent Mentor plan without reading email or research fields", () => {
  const value = requestModule.buildCloudHandoffRequest({
    workflow: "learning_plan",
    mentorValues: mentorValues(),
    researchValues: null,
    emailRecipient: "Không thuộc Mentor",
  });

  assert.equal(value.workflow, "learning_plan");
  assert.equal(value.recipient, null);
  assert.match(value.objective, /Giao tiếp tiếng Anh/u);
  assert.match(value.constraints.join("\n"), /6 tuần, 4 phiên mỗi tuần/u);
  assert.equal(Object.isFrozen(value), true);
  assert.equal(Object.isFrozen(value.constraints), true);
});

test("builds an independent Language Coach turn without composing specialists", () => {
  const value = requestModule.buildCloudHandoffRequest({
    workflow: "language_practice",
    languageCoachValues: languageCoachValues(),
    mentorValues: null,
    researchValues: null,
    emailRecipient: "Không thuộc Language Coach",
  });

  assert.equal(value.workflow, "language_practice");
  assert.equal(value.recipient, null);
  assert.match(value.objective, /luyện tập có hướng dẫn/u);
  assert.match(value.objective, /Hỏi đường khi đi du lịch/u);
  assert.match(value.constraints.join("\n"), /CEFR: A2/u);
  assert.equal(Object.isFrozen(value), true);
  assert.equal(Object.isFrozen(value.constraints), true);
});

test("preserves safe email draft behavior without reading research fields", () => {
  const value = requestModule.buildCloudHandoffRequest({
    workflow: "email_draft",
    researchValues: null,
    emailObjective: "  Soạn email xác nhận lịch họp  ",
    emailConstraintsText: "Ngắn gọn\n\nLịch sự",
    emailRecipient: "  Chị An — quản lý dự án  ",
  });

  assert.deepEqual(value, {
    workflow: "email_draft",
    objective: "Soạn email xác nhận lịch họp",
    constraints: ["Ngắn gọn", "Lịch sự"],
    recipient: "Chị An — quản lý dự án",
  });
});

test("returns field-aware validation errors for incomplete requests", () => {
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "public_research",
        researchValues: researchValues({ topic: "" }),
      }),
    (error) =>
      error instanceof requestModule.ResearchFormValidationError &&
      error.errors[0].field === "topic",
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "email_draft",
        emailObjective: "",
        emailRecipient: "Người nhận",
      }),
    (error) =>
      error instanceof requestModule.CloudHandoffRequestValidationError &&
      error.field === "cloudObjective",
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "email_draft",
        emailObjective: "Soạn email",
        emailRecipient: "",
      }),
    (error) =>
      error instanceof requestModule.CloudHandoffRequestValidationError &&
      error.field === "cloudRecipient",
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "learning_plan",
        mentorValues: mentorValues({ topic: "" }),
      }),
    (error) =>
      error instanceof requestModule.MentorPlanValidationError &&
      error.field === "mentorTopic",
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "language_practice",
        languageCoachValues: languageCoachValues({ topic: "" }),
      }),
    (error) =>
      error instanceof requestModule.LanguageCoachValidationError &&
      error.field === "languageCoachTopic",
  );
});

test("rejects unsupported workflows and oversized email constraints", () => {
  assert.throws(
    () => requestModule.buildCloudHandoffRequest({ workflow: "unknown" }),
    /chưa được hỗ trợ/i,
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "public_research_then_email_draft",
        researchValues: researchValues(),
        emailRecipient: "Ban dự án công khai",
      }),
    /chưa được hỗ trợ/i,
  );
  assert.throws(
    () =>
      requestModule.buildCloudHandoffRequest({
        workflow: "email_draft",
        emailObjective: "Soạn email",
        emailRecipient: "Người nhận",
        emailConstraintsText: Array.from({ length: 9 }, (_, index) =>
          `Yêu cầu ${index + 1}`,
        ).join("\n"),
      }),
    (error) =>
      error instanceof requestModule.CloudHandoffRequestValidationError &&
      error.field === "cloudConstraints",
  );
});
