import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function sourceFor(relativePath) {
  return readFile(new URL(relativePath, import.meta.url), "utf8");
}

function dataUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const registrySource = await sourceFor(
  "../../src/interfaces/static/js/research-intent-registry.js",
);
const registryUrl = dataUrl(registrySource);
const stateSource = (
  await sourceFor("../../src/interfaces/static/js/research-form-state.js")
).replace("./research-intent-registry.js", registryUrl);
const stateUrl = dataUrl(stateSource);
const builderSource = (
  await sourceFor("../../src/interfaces/static/js/research-request-builder.js")
)
  .replace("./research-intent-registry.js", registryUrl)
  .replace("./research-form-state.js", stateUrl);

const registry = await import(registryUrl);
const formState = await import(stateUrl);
const builder = await import(dataUrl(builderSource));

function commonValues(overrides = {}) {
  return {
    topic: "Một chủ đề công khai",
    intent: "understand",
    knowledgeLevel: "basic",
    outputFormat: "summary_with_sources",
    language: "vi",
    sourcePriority: "official",
    extraNote: "Không suy đoán khi thiếu bằng chứng.",
    ...overrides,
  };
}

function completeState(intent, intentFields, common = {}) {
  return formState.createResearchFormState({
    ...commonValues({ intent, ...common }),
    intentFields,
  });
}

test("registry exposes eight immutable, domain-independent research intents", () => {
  const expectedIds = [
    "understand",
    "learn_skill",
    "learning_plan",
    "compare",
    "latest",
    "fact_check",
    "explore_perspectives",
    "solve_problem",
  ];
  const intents = registry.listResearchIntents();

  assert.deepEqual(intents.map(({ id }) => id), expectedIds);
  assert.equal(registry.listIntents(), intents);
  assert.equal(Object.isFrozen(intents), true);
  assert.equal(Object.isFrozen(intents[0]), true);
  assert.equal(registry.getIntent("latest"), registry.getResearchIntent("latest"));
  assert.equal(registry.getResearchIntent("unknown"), null);
  for (const intent of intents) {
    assert.equal(typeof intent.label, "string");
    assert.equal(typeof intent.description, "string");
    assert.ok(intent.fields.length <= 3);
    assert.equal(Object.isFrozen(intent.fields), true);
    for (const field of intent.fields) {
      assert.equal(field.kind, field.type);
      assert.match(field.kind, /^(text|textarea|select|checkbox)$/);
      if (field.options) {
        assert.equal(Object.isFrozen(field.options), true);
        assert.ok(field.options.every((item) => item.value && item.label));
      }
    }
  }

  assert.deepEqual(
    registry.COMMON_RESEARCH_FIELDS.map(({ id }) => id),
    [
      "topic",
      "intent",
      "knowledgeLevel",
      "outputFormat",
      "language",
      "sourcePriority",
      "extraNote",
    ],
  );
  assert.deepEqual(
    registry.COMMON_RESEARCH_FIELDS
      .filter(({ required }) => required)
      .map(({ id }) => id),
    ["topic", "intent", "knowledgeLevel", "outputFormat"],
  );
});

test("state updates immutably, applies intent defaults, and clears stale dynamic fields", () => {
  const blank = formState.createResearchFormState();
  const withIntent = formState.updateResearchFormState(
    blank,
    "intent",
    "latest",
  );

  assert.equal(blank.intent, "");
  assert.deepEqual(blank.intentFields, {});
  assert.equal(withIntent.intentFields.timeRange, "6_months");
  assert.equal(withIntent.intentFields.resultCount, "5");
  assert.equal(withIntent.intentFields.includeMaturity, true);
  assert.equal(Object.isFrozen(withIntent), true);
  assert.equal(Object.isFrozen(withIntent.intentFields), true);

  const changed = formState.updateResearchFormState(
    withIntent,
    "resultCount",
    "10",
  );
  assert.equal(withIntent.intentFields.resultCount, "5");
  assert.equal(changed.intentFields.resultCount, "10");

  const switched = formState.updateResearchFormState(
    changed,
    "intent",
    "compare",
  );
  assert.deepEqual(switched.intentFields, {
    candidates: "",
    criteria: "",
    recommendationContext: "",
  });
  assert.equal(formState.researchFormValue(switched, "candidates"), "");
  assert.deepEqual(
    formState.researchFieldsForState(switched).map(({ id }) => id),
    ["candidates", "criteria", "recommendationContext"],
  );
});

test("state rejects unknown, malformed, oversized, or widened input", () => {
  const latest = formState.createResearchFormState({
    ...commonValues({ intent: "latest" }),
    intentFields: {},
  });

  assert.throws(
    () => formState.updateResearchFormState(latest, "timeRange", "forever"),
    /unsupported option/i,
  );
  assert.throws(
    () => formState.updateResearchFormState(latest, "includeMaturity", "yes"),
    /boolean/i,
  );
  assert.throws(
    () => formState.updateResearchFormState(latest, "unknownField", "x"),
    /unknown research field/i,
  );
  assert.throws(
    () => formState.createResearchFormState({ internalPrompt: "unsafe" }),
    /unknown field/i,
  );
  assert.throws(
    () => formState.createResearchFormState({ topic: null }),
    /must be a string/i,
  );
  assert.throws(
    () =>
      formState.createResearchFormState({
        ...commonValues({ intent: "latest" }),
        intentFields: { rawSchema: "{}" },
      }),
    /unknown field/i,
  );
  assert.throws(
    () =>
      formState.updateResearchFormState(
        formState.createResearchFormState(),
        "topic",
        "x".repeat(1_001),
      ),
    /maximum length/i,
  );
});

test("validation reports incomplete common and intent-specific fields without mutating state", () => {
  const state = formState.createResearchFormState({
    ...commonValues({
      topic: "",
      intent: "solve_problem",
      knowledgeLevel: "",
      outputFormat: "",
    }),
    intentFields: {},
  });
  const result = formState.validateResearchFormState(state);

  assert.equal(result.valid, false);
  assert.deepEqual(
    result.errors.map(({ field }) => field),
    ["topic", "knowledgeLevel", "outputFormat", "situation", "desiredOutcome"],
  );
  assert.equal(Object.isFrozen(result), true);
  assert.equal(Object.isFrozen(result.errors), true);
  assert.throws(
    () => builder.buildResearchRequest(state),
    (error) =>
      error instanceof builder.ResearchFormValidationError &&
      error.errors[0].field === "topic",
  );
});

test("builder creates deterministic bounded API input for English and Data learning", () => {
  const english = completeState(
    "learn_skill",
    {
      targetOutcome: "Giao tiếp trong các tình huống du lịch cơ bản",
      timeCommitment: "30_minutes_daily",
      practiceMode: "exercises",
    },
    { topic: "Tiếng Anh giao tiếp" },
  );
  const data = completeState(
    "learning_plan",
    {
      targetOutcome: "Hoàn thành một dự án phân tích dữ liệu nhỏ",
      timeCommitment: "60_minutes_daily",
      duration: "12_weeks",
    },
    { topic: "Phân tích dữ liệu với SQL và Python" },
  );

  assert.deepEqual(builder.buildResearchRequest(english), {
    objective:
      "Tìm và kiểm chứng tài liệu để học kỹ năng hoặc chủ đề: Tiếng Anh giao tiếp.",
    constraints: [
      "Trình bày phù hợp với người đã biết kiến thức cơ bản.",
      "Trình bày phần kết quả chính dưới dạng tóm tắt có nguồn tham khảo.",
      "Trả lời bằng tiếng Việt.",
      "Ưu tiên nguồn chính thức.",
      "Yêu cầu bổ sung: Không suy đoán khi thiếu bằng chứng.",
      "Kết quả thực hành mong muốn: Giao tiếp trong các tình huống du lịch cơ bản",
      "Thời gian học: 30 phút mỗi ngày",
      "Cách luyện tập: nhiều bài tập ngắn",
    ],
  });
  const firstData = builder.buildResearchRequest(data);
  const secondData = builder.buildResearchRequest(data);
  assert.deepEqual(firstData, secondData);
  assert.notEqual(firstData, secondData);
  assert.equal(Object.isFrozen(firstData), true);
  assert.equal(Object.isFrozen(firstData.constraints), true);
});

test("builder supports spiritual research while separating belief and evidence", () => {
  const spiritual = completeState(
    "explore_perspectives",
    {
      perspectiveMode: "scientific_cultural",
      traditionOrRegion: "Phật giáo và tín ngưỡng dân gian Việt Nam",
      distinguishEvidence: true,
    },
    {
      topic: "Ý nghĩa của giấc mơ",
      sourcePriority: "academic",
      extraNote: "Không khẳng định điều chưa được kiểm chứng là sự thật.",
    },
  );
  const request = builder.buildResearchRequest(spiritual);

  assert.match(request.objective, /Khám phá nhiều góc nhìn/);
  assert.ok(
    request.constraints.includes(
      "Phân biệt rõ niềm tin, trải nghiệm cá nhân và bằng chứng nghiên cứu.",
    ),
  );
  assert.equal(request.constraints.length, 8);
});

test("all eight intents build only the existing objective and constraints contract", () => {
  const examples = {
    understand: { focus: "Khái niệm cốt lõi", depth: "standard", includeExamples: true },
    learn_skill: {
      targetOutcome: "Tự thực hành được",
      timeCommitment: "15_minutes_daily",
      practiceMode: "guided",
    },
    learning_plan: {
      targetOutcome: "Hoàn thành kiến thức nền",
      timeCommitment: "flexible",
      duration: "4_weeks",
    },
    compare: {
      candidates: "Lựa chọn A và lựa chọn B",
      criteria: "Chi phí và độ khó",
      recommendationContext: "Dành cho người mới",
    },
    latest: { timeRange: "3_months", resultCount: "3", includeMaturity: true },
    fact_check: {
      claim: "Một nhận định công khai",
      claimContext: "Được công bố trong năm nay",
      evidenceStandard: "balanced",
    },
    explore_perspectives: {
      perspectiveMode: "balanced",
      traditionOrRegion: "Việt Nam",
      distinguishEvidence: true,
    },
    solve_problem: {
      situation: "Chưa biết bắt đầu từ đâu",
      desiredOutcome: "Có bước đầu tiên rõ ràng",
      practicalConstraints: "30 phút mỗi ngày",
    },
  };

  for (const [intent, intentFields] of Object.entries(examples)) {
    const request = builder.buildResearchRequest(
      completeState(intent, intentFields, {
        language: "",
        sourcePriority: "",
        extraNote: "",
      }),
    );
    assert.deepEqual(Object.keys(request), ["objective", "constraints"]);
    assert.ok(request.objective.length <= builder.RESEARCH_REQUEST_LIMITS.objective);
    assert.ok(request.constraints.length <= builder.RESEARCH_REQUEST_LIMITS.constraints);
    assert.ok(
      request.constraints.every(
        (item) => item.length <= builder.RESEARCH_REQUEST_LIMITS.constraintLength,
      ),
    );
  }

  assert.doesNotMatch(builderSource, /TASK_JSON|RESPONSE_SCHEMA|HANDOFF_BINDING/);
});
