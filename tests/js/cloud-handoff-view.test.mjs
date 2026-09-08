import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiSource = await readFile(
  new URL("../../src/interfaces/static/js/ui.js", import.meta.url),
  "utf8",
);
const previewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-prompt-preview.js",
    import.meta.url,
  ),
  "utf8",
);
const executionChannelSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-execution-channel.js",
    import.meta.url,
  ),
  "utf8",
);
const specialistWorkspaceViewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/specialist-workspace-view.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./ui.js"', JSON.stringify(dataModule(uiSource)))
  .replace(
    '"./access-capabilities.js?v=20260902-hybrid-storage-1"',
    JSON.stringify(dataModule("export const dashboardRequestAllowed = () => true;")),
  )
  .replace(
    '"./specialist-execution-channel.js"',
    JSON.stringify(dataModule(executionChannelSource)),
  );
const emailDraftViewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/email-draft-view.js",
    import.meta.url,
  ),
  "utf8",
);
const languageCoachViewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/language-coach-view.js",
    import.meta.url,
  ),
  "utf8",
);
const publicResearchViewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/public-research-view.js",
    import.meta.url,
  ),
  "utf8",
);
const knowledgeSourceViewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/knowledge-source-view.js",
    import.meta.url,
  ),
  "utf8",
);
const boundPublicResearchViewSource = publicResearchViewSource.replace(
  '"./knowledge-source-view.js"',
  JSON.stringify(dataModule(knowledgeSourceViewSource)),
);
const mentorPlanViewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/mentor-plan-view.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace(
    '"./mentor-todo-view.js"',
    JSON.stringify(
      dataModule(`
        export const renderMentorTodoSelector = (container, value) => {
          globalThis.__mentorSnapshots = globalThis.__mentorSnapshots || [];
          globalThis.__mentorSnapshots.push(value);
          return true;
        };
      `),
    ),
  )
  .replace(
    '"./mentor-project-execution-view.js"',
    JSON.stringify(
      dataModule(`
        export const renderMentorProjectExecutionLauncher = (container, value) => {
          globalThis.__mentorProjectSnapshots = globalThis.__mentorProjectSnapshots || [];
          globalThis.__mentorProjectSnapshots.push(value);
          return true;
        };
      `),
    ),
  );
const viewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/cloud-handoff-view.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./ui.js"', JSON.stringify(dataModule(uiSource)))
  .replace(
    '"./cloud-prompt-preview.js"',
    JSON.stringify(dataModule(previewSource)),
  )
  .replace(
    '"./specialist-execution-channel.js"',
    JSON.stringify(dataModule(executionChannelSource)),
  )
  .replace(
    '"./specialist-workspace-view.js?v=20260901-ux-refresh-1"',
    JSON.stringify(dataModule(specialistWorkspaceViewSource)),
  )
  .replace(
    '"./access-capabilities.js?v=20260902-hybrid-storage-1"',
    JSON.stringify(
      dataModule("export const dashboardRequestAllowed = () => true;"),
    ),
  )
  .replace(
    '"./email-draft-view.js"',
    JSON.stringify(dataModule(emailDraftViewSource)),
  )
  .replace(
    '"./language-coach-view.js"',
    JSON.stringify(dataModule(languageCoachViewSource)),
  )
  .replace(
    '"./mentor-plan-view.js"',
    JSON.stringify(dataModule(mentorPlanViewSource)),
  )
  .replace(
    '"./public-research-view.js"',
    JSON.stringify(dataModule(boundPublicResearchViewSource)),
  )
  .replace(
    '"./mentor-todo-view.js"',
    JSON.stringify(
      dataModule(`
        export const renderMentorTodoSelector = (container, value) => {
          globalThis.__mentorSnapshots = globalThis.__mentorSnapshots || [];
          globalThis.__mentorSnapshots.push(value);
          return true;
        };
      `),
    ),
  )
  .replace(
    '"./mentor-project-execution-view.js"',
    JSON.stringify(
      dataModule(`
        export const renderMentorProjectExecutionLauncher = (container, value) => {
          globalThis.__mentorProjectSnapshots = globalThis.__mentorProjectSnapshots || [];
          globalThis.__mentorProjectSnapshots.push(value);
          return true;
        };
      `),
    ),
  );
const view = await import(dataModule(viewSource));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.textContent = "";
    this.hidden = false;
    this.value = "";
    this.focused = false;
    this.disabled = false;
    this.open = false;
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  focus() {
    this.focused = true;
  }
}

class FakeDocument {
  constructor() {
    this.nodes = new Map();
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  getElementById(id) {
    return this.nodes.get(id) || null;
  }

  add(id, tagName = "div") {
    const node = new FakeElement(tagName, this);
    this.nodes.set(id, node);
    return node;
  }
}

function descendants(node, tagName) {
  const normalized = tagName.toUpperCase();
  const found = [];
  for (const child of node.children) {
    if (child.tagName === normalized) found.push(child);
    found.push(...descendants(child, normalized));
  }
  return found;
}

function installDocument() {
  const documentRef = new FakeDocument();
  for (const [id, tag] of [
    ["cloudResultContent", "div"],
    ["cloudResultCard", "article"],
    ["cloudPromptCard", "article"],
    ["cloudResultInputCard", "article"],
    ["cloudResultHeading", "h3"],
    ["cloudWorkflowStatus", "p"],
    ["cloudPromptOutput", "textarea"],
    ["cloudPromptPreview", "div"],
    ["copyCloudPromptButton", "button"],
    ["cloudTechnicalContract", "details"],
    ["cloudResultInput", "textarea"],
    ["cloudPromptStepLabel", "span"],
    ["cloudResultStepLabel", "span"],
    ["cloudExecutionProgress", "p"],
    ["saveSpecialistKnowledgeButton", "button"],
    ["saveSpecialistKnowledgeStatus", "p"],
    ["localLlmStatus", "strong"],
    ["manualCloudStatus", "strong"],
    ["apiCloudStatus", "strong"],
    ["specialistWorkspaceStatus", "p"],
    ["refreshCloudStatusButton", "button"],
  ]) {
    documentRef.add(id, tag);
  }
  globalThis.document = documentRef;
  return documentRef;
}

test("shows Local, manual, and Cloud API readiness independently", () => {
  const documentRef = installDocument();

  const availability = view.applyCloudAvailability({
    available: true,
    api_available: false,
    local_available: true,
    local_workflows: ["language_practice"],
    manual_available: true,
    message: "Local Language Coach đã sẵn sàng.",
  });

  assert.equal(documentRef.getElementById("localLlmStatus").textContent, "Sẵn sàng");
  assert.equal(documentRef.getElementById("manualCloudStatus").textContent, "Sẵn sàng");
  assert.equal(documentRef.getElementById("apiCloudStatus").textContent, "Đã tắt");
  assert.equal(availability.localAvailable, true);
  assert.deepEqual(availability.localWorkflows, ["language_practice"]);
});

test("uses execution_channel for automatic processing status", () => {
  const documentRef = installDocument();

  view.applyCloudHandoffSnapshot({
    execution_channel: "local",
    state: "submitting",
  });

  assert.match(
    documentRef.getElementById("cloudWorkflowStatus").textContent,
    /Local LLM.*trên máy/u,
  );
});

function preparedPrompt(task) {
  return (
    "Hướng dẫn" +
    "\nTASK_JSON\n" +
    JSON.stringify(task) +
    "\nRESPONSE_RULES\nChỉ trả JSON" +
    "\nRESPONSE_SCHEMA\n{}"
  );
}

test("shows a natural preview while preserving the exact collapsed contract", () => {
  const documentRef = installDocument();
  const prompt = preparedPrompt({
    capability: "public_research",
    classification: "public",
    constraints: ["Giải thích dễ hiểu"],
    objective: "Tìm công nghệ AI Agent mới nhất",
    reference_date: "2026-08-01",
    requested_action: "read",
  });

  view.showPreparedCloudHandoff({ prompt });

  const previewContainer = documentRef.getElementById("cloudPromptPreview");
  assert.equal(descendants(previewContainer, "h4")[0].textContent, "Mục tiêu");
  assert.equal(
    descendants(previewContainer, "p")[0].textContent,
    "Tìm công nghệ AI Agent mới nhất",
  );
  assert.equal(descendants(previewContainer, "li")[0].textContent, "Giải thích dễ hiểu");
  assert.equal(documentRef.getElementById("cloudPromptOutput").value, prompt);
  assert.equal(documentRef.getElementById("cloudTechnicalContract").open, false);
  assert.equal(documentRef.getElementById("copyCloudPromptButton").disabled, false);
});

test("fails closed and disables copy when the prompt cannot be previewed", () => {
  const documentRef = installDocument();

  view.showPreparedCloudHandoff({ prompt: "Prompt thiếu contract" });

  assert.equal(documentRef.getElementById("copyCloudPromptButton").disabled, true);
  assert.match(
    descendants(documentRef.getElementById("cloudPromptPreview"), "p")[0]
      .textContent,
    /Không thể tạo bản xem trước/,
  );
  assert.equal(
    documentRef.getElementById("cloudWorkflowStatus").dataset.kind,
    "error",
  );
});

test("shows the next prompt and durable DAG progress after step one", () => {
  const documentRef = installDocument();
  const prompt = preparedPrompt({
    capability: "email_draft",
    classification: "public",
    constraints: ["Dùng kết quả nghiên cứu đã kiểm tra"],
    dependency_results: [
      {
        classification: "public",
        output: "PUBLIC_DEPENDENCY_MUST_NOT_RENDER",
        output_fingerprint: "a".repeat(64),
        provenance_fingerprint: "b".repeat(64),
        step_id: "s1",
        truncated: false,
      },
    ],
    objective: "Soạn email tóm tắt",
    reference_date: "2026-08-05",
    requested_action: "draft",
  });

  const state = view.applyCloudHandoffSnapshot({
    execution_mode: "manual",
    state: "prepared",
    workflow: "email_draft",
    step_id: "s2",
    completed_steps: 1,
    total_steps: 2,
    prompt,
  });

  assert.equal(state, "prepared");
  assert.equal(
    documentRef.getElementById("cloudPromptStepLabel").textContent,
    "Prompt 2/2",
  );
  assert.equal(
    documentRef.getElementById("cloudResultStepLabel").textContent,
    "Kết quả 2/2",
  );
  assert.match(
    documentRef.getElementById("cloudWorkflowStatus").textContent,
    /Đã hoàn thành bước 1\/2/,
  );
  const previewText = descendants(
    documentRef.getElementById("cloudPromptPreview"),
    "p",
  ).map((node) => node.textContent);
  assert.equal(previewText.some((text) => /1 kết quả/.test(text)), true);
  assert.equal(
    previewText.some((text) => /PUBLIC_DEPENDENCY_MUST_NOT_RENDER/.test(text)),
    false,
  );
  assert.equal(documentRef.getElementById("cloudPromptOutput").value, prompt);
});

test("explains a web-unavailable failure without displaying its machine code", () => {
  const documentRef = installDocument();

  const state = view.applyCloudHandoffSnapshot({
    state: "failed",
    failure_reason: "web_research_unavailable",
  });

  const status = documentRef.getElementById("cloudWorkflowStatus");
  assert.equal(state, "failed");
  assert.match(status.textContent, /không thể truy cập web/);
  assert.match(status.textContent, /không có kết quả nghiên cứu nào được chấp nhận/);
  assert.doesNotMatch(status.textContent, /web_research_unavailable/);
  assert.equal(status.dataset.kind, "error");
});

test("uses a safe generic message for other accepted advisory failures", () => {
  const documentRef = installDocument();

  view.applyCloudHandoffSnapshot({
    state: "failed",
    failure_reason: "cloud_advisory_failed",
  });

  const message = documentRef.getElementById("cloudWorkflowStatus").textContent;
  assert.match(message, /không có kết quả nào được chấp nhận/);
  assert.doesNotMatch(message, /cloud_advisory_failed/);
});

test("renders untrusted email content as literal text, never HTML", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';

  view.showCompletedCloudHandoff({
    workflow: "email_draft",
    result: {
      subject: attack,
      body: `<script>${attack}</script>`,
      assumptions: [attack],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(descendants(container, "p")[0].textContent, attack);
  assert.equal(
    descendants(container, "pre")[0].textContent,
    `<script>${attack}</script>`,
  );
  assert.equal(descendants(container, "img").length, 0);
  assert.equal(descendants(container, "script").length, 0);
  assert.equal(documentRef.getElementById("cloudResultCard").hidden, false);
});

test("renders the validated Mentor plan contract as literal structured text", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';
  globalThis.__mentorSnapshots = [];

  view.showCompletedCloudHandoff({
    workflow: "learning_plan",
    result: {
      schema_version: "learning_plan_result.v1",
      title: `Lộ trình ${attack}`,
      goal: "Tự hoàn thành một dự án nhỏ",
      assumptions: ["Có máy tính cá nhân"],
      pace: {
        weeks: 8,
        sessions_per_week: 3,
        minutes_per_session: 45,
      },
      stages: [
        {
          stage_id: "p1",
          title: attack,
          objective: "Hiểu nền tảng",
          estimated_sessions: 4,
          activities: ["Đọc khái niệm", attack],
          deliverable: "Một ghi chú tóm tắt",
          completion_criteria: ["Tự giải thích được bằng lời"],
        },
      ],
      first_session: {
        objective: "Thiết lập mục tiêu",
        steps: ["Viết câu hỏi", "Xác định đầu ra"],
        deliverable: "Một brief học tập",
      },
      review_questions: ["Điều gì còn chưa rõ?"],
      research_questions: ["Nguồn nào cần kiểm chứng?"],
      safety_notes: ["Không đưa dữ liệu công ty vào AI bên ngoài"],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  const text = [
    ...descendants(container, "h4"),
    ...descendants(container, "h5"),
    ...descendants(container, "strong"),
    ...descendants(container, "p"),
    ...descendants(container, "li"),
  ].map((node) => node.textContent).join("\n");
  assert.match(text, /8 tuần · 3 phiên\/tuần · 45 phút\/phiên/u);
  assert.match(text, /p1/u);
  assert.match(text, /Một brief học tập/u);
  assert.match(text, /Nguồn nào cần kiểm chứng/u);
  assert.match(text, /Không đưa dữ liệu công ty/u);
  assert.match(text, /<img src=x/u);
  assert.equal(descendants(container, "img").length, 0);
  assert.equal(descendants(container, "script").length, 0);
  assert.equal(globalThis.__mentorSnapshots.length, 1);
});

test("does not render a Mentor result with an unknown schema", () => {
  const documentRef = installDocument();

  view.showCompletedCloudHandoff({
    workflow: "learning_plan",
    result: {
      schema_version: "learning_plan_result.v2",
      title: "MUST_NOT_RENDER_AS_PLAN",
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(
    descendants(container, "p")[0].textContent,
    "Kết quả có loại không được hỗ trợ.",
  );
  assert.doesNotMatch(
    descendants(container, "p")[0].textContent,
    /MUST_NOT_RENDER_AS_PLAN/u,
  );
});

test("renders the exact Language Coach v1 result as literal structured text", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';

  view.showCompletedCloudHandoff({
    workflow: "language_practice",
    result: {
      schema_version: "language_coach_result.v1",
      coach_reply: `Welcome! ${attack}`,
      learner_feedback: "Bạn truyền đạt đúng ý và cần sửa danh từ số nhiều.",
      corrections: [
        {
          original: "a bowl of noodle",
          corrected: "a bowl of noodles",
          explanation: attack,
          category: "grammar",
        },
      ],
      useful_phrases: [
        {
          phrase: "Could I have…?",
          meaning: "Cho tôi gọi… được không?",
          example: "Could I have the menu, please?",
        },
      ],
      next_prompt: "Now ask for the bill.",
      assumptions: ["Người học đang luyện giao tiếp lịch sự."],
      safety_notes: ["Không chấm phát âm từ transcript."],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  const text = [
    ...descendants(container, "h4"),
    ...descendants(container, "strong"),
    ...descendants(container, "pre"),
    ...descendants(container, "p"),
    ...descendants(container, "li"),
  ].map((node) => node.textContent).join("\n");
  assert.match(text, /Phản hồi của Coach/u);
  assert.match(text, /Nhận xét cho người học/u);
  assert.match(text, /a bowl of noodles/u);
  assert.match(text, /Could I have…\?/u);
  assert.match(text, /Now ask for the bill/u);
  assert.match(text, /Không chấm phát âm/u);
  assert.match(text, /<img src=x/u);
  assert.equal(descendants(container, "img").length, 0);
  assert.equal(descendants(container, "script").length, 0);
});

test("completed local result visibly binds channel provider and model", () => {
  const documentRef = installDocument();
  view.showCompletedCloudHandoff({
    execution_channel: "local",
    provider_id: "ollama_local_email_draft",
    model_id: "qwen2.5:3b-instruct",
    workflow: "email_draft",
    result: { subject: "Synthetic", body: "Draft only", assumptions: [] },
  });
  const first = descendants(documentRef.getElementById("cloudResultContent"), "p")[0];
  assert.equal(
    first.textContent,
    "Kênh: local · Nhà cung cấp: ollama_local_email_draft · Mô hình: qwen2.5:3b-instruct",
  );
  assert.equal(descendants(documentRef.getElementById("cloudResultContent"), "details").length, 1);
});

test("does not render a Language Coach result with an unknown schema", () => {
  const documentRef = installDocument();

  view.showCompletedCloudHandoff({
    workflow: "language_practice",
    result: {
      schema_version: "language_coach_result.v2",
      coach_reply: "MUST_NOT_RENDER_AS_LANGUAGE_COACH",
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(
    descendants(container, "p")[0].textContent,
    "Kết quả có loại không được hỗ trợ.",
  );
  assert.doesNotMatch(
    descendants(container, "p")[0].textContent,
    /MUST_NOT_RENDER_AS_LANGUAGE_COACH/u,
  );
});

test("does not render removed combined-workflow results as email drafts", () => {
  const documentRef = installDocument();

  view.showCompletedCloudHandoff({
    workflow: "public_research_then_email_draft",
    completed_steps: 2,
    total_steps: 2,
    result: {
      subject: "Tóm tắt nghiên cứu",
      body: "Nội dung công khai",
      assumptions: [],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(descendants(container, "p")[0].textContent, "Kết quả có loại không được hỗ trợ.");
  assert.equal(descendants(container, "pre").length, 0);
});

test("rejects a non-HTTPS citation instead of displaying or binding it", () => {
  const documentRef = installDocument();

  view.showCompletedCloudHandoff({
    workflow: "public_research",
    result: {
      summary: "Tóm tắt",
      claims: [{ text: "Kết luận", citation_ids: ["s1"] }],
      citations: [{ citation_id: "s1", url: "javascript:alert(1)" }],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(descendants(container, "a").length, 0);
  assert.doesNotMatch(
    descendants(container, "li").map((node) => node.textContent).join("\n"),
    /javascript:alert/u,
  );
  assert.equal(descendants(container, "span").length, 0);
});

test("preserves structured research output as literal plain text", () => {
  const documentRef = installDocument();
  const structured = "Bước 1: Học nền tảng\n- Bài tập: <img onerror=alert(1)>";

  view.showCompletedCloudHandoff({
    workflow: "public_research",
    result: {
      summary: structured,
      claims: [{ text: "Kết luận", citation_ids: ["s1"] }],
      citations: [{ citation_id: "s1", url: "https://example.com" }],
    },
  });

  const container = documentRef.getElementById("cloudResultContent");
  assert.equal(descendants(container, "h4")[0].textContent, "Kết quả");
  assert.equal(descendants(container, "pre")[0].textContent, structured);
  assert.equal(descendants(container, "img").length, 0);
});
