import { renderAskKnowledgeResult } from "/static/js/ask-my-knowledge-view.js?v=20260829-phase25-local-ai-2";
import { showCompletedCloudHandoff } from "/static/js/cloud-handoff-view.js";
import {
  renderHandoffReviewDetail,
  renderHandoffReviewList,
} from "/static/js/handoff-review-view.js";

const allowed = new Set(["language", "mentor", "email", "knowledge", "review", "error"]);
const workflow = new URLSearchParams(location.search).get("workflow") || "language";
const selected = allowed.has(workflow) ? workflow : "language";
const identity = Object.freeze({
  execution_channel: "local",
  model_id: "qwen2.5:3b-instruct",
});

for (const panel of document.querySelectorAll("main .panel")) panel.classList.remove("active");
const specialist = document.getElementById("cloud-handoff");
const knowledge = document.getElementById("knowledge-search");
const target = selected === "knowledge" ? knowledge : specialist;
target.classList.add("active");
target.hidden = false;

function completed(providerId, kind, result) {
  showCompletedCloudHandoff({
    ...identity,
    completed_steps: 1,
    execution_id: "b".repeat(32),
    execution_mode: "api",
    provider_id: providerId,
    state: "completed",
    total_steps: 1,
    workflow: kind,
    result,
  });
}

if (selected === "language") {
  completed("ollama_local_language_coach", "language_practice", {
    schema_version: "language_coach_result.v1",
    coach_reply: "Welcome! Could I have the menu, please?",
    learner_feedback: "Bạn truyền đạt đúng ý và cần sửa danh từ số nhiều.",
    corrections: [{
      category: "grammar",
      original: "a bowl of noodle",
      corrected: "a bowl of noodles",
      explanation: "Dùng danh từ số nhiều trong ngữ cảnh này.",
    }],
    useful_phrases: [{
      phrase: "Could I have…?",
      meaning: "Cho tôi gọi… được không?",
      example: "Could I have the menu, please?",
    }],
    next_prompt: "Now ask for the bill.",
    assumptions: ["Synthetic A2 practice"],
    safety_notes: ["Local advisory only"],
  });
} else if (selected === "mentor") {
  completed("ollama_local_mentor", "learning_plan", {
    schema_version: "learning_plan_result.v1",
    title: "Lộ trình synthetic local-first",
    goal: "Hoàn thành một prototype nhỏ",
    assumptions: ["Dữ liệu hoàn toàn synthetic"],
    pace: { weeks: 2, sessions_per_week: 3, minutes_per_session: 30 },
    stages: [{
      stage_id: "p1",
      title: "Nền tảng",
      objective: "Hiểu contract local-first",
      estimated_sessions: 2,
      activities: ["Đọc contract", "Viết checklist"],
      deliverable: "Checklist synthetic",
      completion_criteria: ["Giải thích được boundary"],
    }],
    first_session: {
      objective: "Lập checklist",
      steps: ["Đọc", "Tóm tắt"],
      deliverable: "Một checklist",
    },
    review_questions: ["Boundary nào quan trọng nhất?"],
    research_questions: [],
    safety_notes: ["Model output không có write authority"],
  });
} else if (selected === "email") {
  completed("ollama_local_email_draft", "email_draft", {
    schema_version: "email_draft_result.v1",
    subject: "Bản nháp synthetic",
    body: "Xin chào,\n\nĐây là bản nháp local và chưa được gửi.\n",
    assumptions: ["Không có người nhận thật"],
  });
} else if (selected === "knowledge") {
  document.getElementById("askKnowledgeSurface").hidden = false;
  document.getElementById("askKnowledgeStatus").textContent =
    "Kênh: local · Provider: ollama_local_knowledge_answer · Model: qwen2.5:3b-instruct";
  renderAskKnowledgeResult({
    status: "answered",
    answer: "Canonical store nằm trên Mac và iPhone chỉ truy cập từ xa.",
    claims: [{ claim_id: "C1", text: "Không có replication.", source_references: ["S1"] }],
    sources: [{ source_id: "S1", source_label: "Note local", reference: "synthetic.md", title: "Contract synthetic" }],
    limitations: ["Chỉ grounded trên context synthetic"],
  });
} else if (selected === "review") {
  const record = {
    execution_id: "a".repeat(32),
    state: "needs_review",
    workflow: "language_practice",
    execution_channel: "local",
    provider_id: "ollama_local_language_coach",
    model_id: "qwen2.5:3b-instruct",
    created_at: "2026-08-29T10:00:00+07:00",
    updated_at: "2026-08-29T10:01:00+07:00",
    failure_code: "local_result_uncertain",
    completed_steps: 0,
    total_steps: 1,
    attempt_count: 1,
  };
  renderHandoffReviewList([record]);
  renderHandoffReviewDetail(record);
} else {
  document.getElementById("cloudResultCard").hidden = true;
  const status = document.getElementById("cloudWorkflowStatus");
  status.dataset.kind = "error";
  status.textContent =
    "Local LLM không hoàn tất. Không retry, không đổi model và không fallback Cloud.";
  status.tabIndex = -1;
  status.focus();
}

document.documentElement.dataset.phase25Evidence = JSON.stringify({
  cloud: 0,
  domainWrites: 0,
  external: 0,
  realData: 0,
  selected,
});
