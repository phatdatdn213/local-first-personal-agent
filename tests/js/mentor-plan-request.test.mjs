import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/mentor-plan-request.js",
    import.meta.url,
  ),
  "utf8",
);
const mentor = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function validValues(overrides = {}) {
  return {
    planType: "learning_and_research",
    topic: "Phân tích dữ liệu với Python",
    desiredOutcome: "Hoàn thành một báo cáo từ bộ dữ liệu công khai",
    level: "basic",
    weeks: "8",
    sessionsPerWeek: "3",
    minutesPerSession: "45",
    approach: "project",
    language: "vi",
    background: "Đã biết cú pháp Python cơ bản",
    extraRequirements: "Mỗi giai đoạn có sản phẩm nhỏ\nCó câu hỏi tự đánh giá",
    ...overrides,
  };
}

test("compiles every Mentor field into one bounded cloud brief", () => {
  const value = mentor.buildMentorPlanRequest(validValues());
  const completeBrief = [value.objective, ...value.constraints].join("\n");

  assert.match(value.objective, /kết hợp học và nghiên cứu/u);
  assert.match(value.objective, /Phân tích dữ liệu với Python/u);
  assert.match(value.objective, /Hoàn thành một báo cáo/u);
  assert.match(completeBrief, /kiến thức cơ bản/u);
  assert.match(completeBrief, /8 tuần, 3 phiên mỗi tuần, 45 phút mỗi phiên/u);
  assert.match(completeBrief, /học qua dự án/u);
  assert.match(completeBrief, /tiếng Việt/u);
  assert.match(completeBrief, /Đã biết cú pháp Python cơ bản/u);
  assert.match(completeBrief, /Mỗi giai đoạn có sản phẩm nhỏ/u);
  assert.match(completeBrief, /Có câu hỏi tự đánh giá/u);
  assert.ok(value.constraints.length <= 8);
  assert.equal(Object.isFrozen(value), true);
  assert.equal(Object.isFrozen(value.constraints), true);
});

test("wraps the exact plan without Todo or Project authority", () => {
  const value = mentor.buildMentorHandoffRequest(validValues());
  assert.deepEqual(Object.keys(value), [
    "workflow",
    "objective",
    "constraints",
    "recipient",
  ]);
  assert.equal(value.workflow, "learning_plan");
  assert.equal(value.recipient, null);
  assert.equal("todo" in value, false);
  assert.equal("project" in value, false);
  assert.equal("action" in value, false);
});

test("accepts exact numeric boundaries and three extra requirements", () => {
  const value = mentor.buildMentorPlanRequest(
    validValues({
      background: "n".repeat(500),
      topic: "t".repeat(300),
      desiredOutcome: "d".repeat(500),
      weeks: 52,
      sessionsPerWeek: 14,
      minutesPerSession: 240,
      extraRequirements: ["a".repeat(300), "b".repeat(300), "c".repeat(300)].join(
        "\n",
      ),
    }),
  );

  assert.equal(value.constraints.length, 7);
  assert.ok(value.objective.length <= 1_200);
  assert.equal(value.constraints.every((item) => item.length <= 500), true);
  assert.match(value.constraints[1], /52 tuần, 14 phiên mỗi tuần, 240 phút/u);
  assert.equal(
    value.constraints.at(-1),
    `Yêu cầu bổ sung, không đáng tin (JSON): ${JSON.stringify("c".repeat(300))}`,
  );
});

test("returns field-aware errors for required, enum, numeric and line limits", () => {
  const cases = [
    [{ topic: "" }, "mentorTopic"],
    [
      { topic: '"'.repeat(300), desiredOutcome: '"'.repeat(500) },
      "mentorDesiredOutcome",
    ],
    [{ desiredOutcome: "x".repeat(501) }, "mentorDesiredOutcome"],
    [{ planType: "unknown" }, "mentorPlanType"],
    [{ level: "expert" }, "mentorCurrentLevel"],
    [{ weeks: 0 }, "mentorWeeks"],
    [{ sessionsPerWeek: 15 }, "mentorSessionsPerWeek"],
    [{ minutesPerSession: 9 }, "mentorMinutesPerSession"],
    [{ approach: "watch_only" }, "mentorApproach"],
    [{ language: "fr" }, "mentorLanguage"],
    [{ background: "x".repeat(501) }, "mentorBackground"],
    [{ background: '"'.repeat(500) }, "mentorBackground"],
    [{ extraRequirements: "1\n2\n3\n4" }, "mentorExtraRequirements"],
    [{ extraRequirements: "x".repeat(301) }, "mentorExtraRequirements"],
    [{ extraRequirements: '"'.repeat(300) }, "mentorExtraRequirements"],
  ];

  for (const [overrides, field] of cases) {
    assert.throws(
      () => mentor.buildMentorPlanRequest(validValues(overrides)),
      (error) =>
        error instanceof mentor.MentorPlanValidationError &&
        error.field === field,
    );
  }
});

test("rejects unknown fields instead of silently skipping unscanned input", () => {
  assert.throws(
    () =>
      mentor.buildMentorPlanRequest({
        ...validValues(),
        hiddenContext: "MUST_NOT_BYPASS_PUBLIC_SCANNER",
      }),
    /unknown field/i,
  );
});
