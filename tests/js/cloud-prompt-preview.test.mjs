import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-prompt-preview.js",
    import.meta.url,
  ),
  "utf8",
);
const preview = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function researchTask(overrides = {}) {
  const values = {
    capability: "public_research",
    classification: "public",
    constraints: ["Trả lời bằng tiếng Việt"],
    objective: "Tìm xu hướng AI Agent mới nhất",
    requested_action: "read",
    ...overrides,
  };
  const task = {
    capability: values.capability,
    classification: values.classification,
    constraints: values.constraints,
    objective: values.objective,
  };
  if (Object.hasOwn(values, "reference_date")) {
    task.reference_date = values.reference_date;
  }
  task.requested_action = values.requested_action;
  for (const key of Object.keys(values).sort()) {
    if (!Object.hasOwn(task, key)) task[key] = values[key];
  }
  return task;
}

function promptFor(task, { duplicateTaskMarker = false } = {}) {
  const taskMarker = duplicateTaskMarker
    ? "\nTASK_JSON\n\nTASK_JSON\n"
    : "\nTASK_JSON\n";
  return (
    "Hướng dẫn an toàn" +
    taskMarker +
    JSON.stringify(task) +
    "\nRESPONSE_RULES\nChỉ trả JSON" +
    "\nRESPONSE_SCHEMA\n{}"
  );
}

test("extracts only allowlisted PUBLIC preview fields from the exact prompt", () => {
  const task = researchTask({ reference_date: "2026-08-01" });
  const result = preview.parseCloudPromptPreview(promptFor(task));

  assert.deepEqual(result, {
    capability: "public_research",
    capabilityLabel: "Nghiên cứu thông tin công khai",
    objective: "Tìm xu hướng AI Agent mới nhất",
    constraints: ["Trả lời bằng tiếng Việt"],
    referenceDate: "2026-08-01",
    dependencyCount: 0,
  });
  assert.equal(Object.isFrozen(result), true);
  assert.equal(Object.isFrozen(result.constraints), true);
});

function dependencyResult(overrides = {}) {
  return {
    classification: "public",
    output: '{"summary":"PUBLIC_CONTEXT_SENTINEL"}',
    output_fingerprint: "a".repeat(64),
    provenance_fingerprint: "b".repeat(64),
    step_id: "s1",
    truncated: false,
    ...overrides,
  };
}

test("accepts a strict v3 dependency projection but returns only its count", () => {
  const task = researchTask({
    capability: "email_draft",
    constraints: ["Dùng dữ kiện đã kiểm tra"],
    dependency_results: [dependencyResult()],
    objective: "Soạn email tóm tắt",
    requested_action: "draft",
  });
  const result = preview.parseCloudPromptPreview(promptFor(task));

  assert.equal(result.dependencyCount, 1);
  assert.equal(result.capability, "email_draft");
  assert.equal(Object.hasOwn(result, "dependency_results"), false);
  assert.doesNotMatch(JSON.stringify(result), /PUBLIC_CONTEXT_SENTINEL/);

  const escapedAtByteBudget = researchTask({
    capability: "email_draft",
    constraints: Array.from({ length: 8 }, () => '"'.repeat(500)),
    dependency_results: [dependencyResult({ output: '"'.repeat(12_000) })],
    objective: '"'.repeat(1_200),
    requested_action: "draft",
  });
  assert.equal(
    preview.parseCloudPromptPreview(promptFor(escapedAtByteBudget)).dependencyCount,
    1,
  );
});

test("rejects malformed, widened, non-public, or oversized v3 dependencies", () => {
  const invalidDependencies = [
    [],
    [dependencyResult(), dependencyResult({ output: "duplicate" })],
    [dependencyResult({ step_id: "s5" })],
    [dependencyResult({ classification: "local_only" })],
    [dependencyResult({ output: "unsafe\u0000control" })],
    [dependencyResult({ output_fingerprint: "A".repeat(64) })],
    [dependencyResult({ provenance_fingerprint: "short" })],
    [dependencyResult({ truncated: "false" })],
    [dependencyResult({ output: "é".repeat(6_001) })],
    [dependencyResult({ internal_plan: "must-not-cross" })],
    [
      dependencyResult({ step_id: "s1" }),
      dependencyResult({ step_id: "s2" }),
      dependencyResult({ step_id: "s3" }),
      dependencyResult({ step_id: "s4" }),
      dependencyResult({ step_id: "s1" }),
    ],
  ];

  for (const dependency_results of invalidDependencies) {
    const task = researchTask({
      capability: "email_draft",
      dependency_results,
      requested_action: "draft",
    });
    assert.equal(preview.parseCloudPromptPreview(promptFor(task)), null);
  }
});

test("rejects incomplete, duplicated, non-canonical, or widened task contracts", () => {
  const canonical = researchTask();
  assert.equal(
    preview.parseCloudPromptPreview(
      "Hướng dẫn\nTASK_JSON\n" + JSON.stringify(canonical),
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(canonical, { duplicateTaskMarker: true }),
    ),
    null,
  );

  const duplicateKeyTask =
    '{"capability":"public_research","classification":"public",' +
    '"constraints":[],"objective":"Một","objective":"Hai",' +
    '"requested_action":"read"}';
  assert.equal(
    preview.parseCloudPromptPreview(
      `Hướng dẫn\nTASK_JSON\n${duplicateKeyTask}\nRESPONSE_RULES\nQuy tắc`,
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      `Hướng dẫn\nTASK_JSON\n ${JSON.stringify(canonical)}\nRESPONSE_RULES\nQuy tắc`,
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(researchTask({ internal_note: "không được phép" })),
    ),
    null,
  );
});

test("accepts the maximum valid objective and constraints without truncation", () => {
  const task = researchTask({
    constraints: Array.from({ length: 8 }, (_, index) =>
      String(index).padEnd(500, "x"),
    ),
    objective: "o".repeat(1_200),
  });
  const result = preview.parseCloudPromptPreview(promptFor(task));

  assert.equal(result.objective.length, 1_200);
  assert.equal(result.constraints.length, 8);
  assert.equal(result.constraints.every((item) => item.length === 500), true);
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(researchTask({ objective: "o".repeat(1_201) })),
    ),
    null,
  );
});

test("accepts the supported email draft binding and rejects unsafe bindings", () => {
  const emailTask = {
    capability: "email_draft",
    classification: "public",
    constraints: [],
    objective: "Soạn bản nháp cảm ơn diễn giả",
    requested_action: "draft",
  };
  assert.equal(
    preview.parseCloudPromptPreview(promptFor(emailTask)).capabilityLabel,
    "Soạn bản nháp email",
  );
  const mentorTask = {
    capability: "learning_plan",
    classification: "public",
    constraints: ["Nhịp thực hiện: 8 tuần, 3 phiên mỗi tuần."],
    objective: "Tạo kế hoạch học phân tích dữ liệu.",
    requested_action: "draft",
  };
  assert.equal(
    preview.parseCloudPromptPreview(promptFor(mentorTask)).capabilityLabel,
    "Người hướng dẫn — lập lộ trình học/nghiên cứu",
  );
  const languageCoachTask = {
    capability: "language_coaching",
    classification: "public",
    constraints: ["Trình độ người học theo CEFR: A2 — sơ cấp."],
    objective: "Thực hiện một lượt hội thoại bằng tiếng Anh.",
    requested_action: "draft",
  };
  assert.equal(
    preview.parseCloudPromptPreview(promptFor(languageCoachTask))
      .capabilityLabel,
    "Huấn luyện ngoại ngữ",
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor({ ...languageCoachTask, requested_action: "read" }),
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor({ ...mentorTask, requested_action: "read" }),
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(researchTask({ classification: "local_only" })),
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(researchTask({ requested_action: "draft" })),
    ),
    null,
  );
  assert.equal(
    preview.parseCloudPromptPreview(
      promptFor(researchTask({ reference_date: "2026-02-30" })),
    ),
    null,
  );
});
