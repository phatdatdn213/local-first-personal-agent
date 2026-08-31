const DEFAULT_PRESENTATION = Object.freeze({
  failureMessage: "Không thể chuẩn bị yêu cầu.",
  prepareButtonLabel: "Chuẩn bị yêu cầu",
  preparingMessage: "Orchestrator đang kiểm tra và chuẩn bị yêu cầu…",
});

const WORKFLOW_PRESENTATIONS = Object.freeze({
  public_research: Object.freeze({
    failureMessage: "Không thể chuẩn bị yêu cầu nghiên cứu.",
    prepareButtonLabel: "Chuẩn bị yêu cầu nghiên cứu",
    preparingMessage: "Orchestrator đang kiểm tra yêu cầu nghiên cứu…",
  }),
  learning_plan: Object.freeze({
    failureMessage: "Không thể chuẩn bị lộ trình.",
    prepareButtonLabel: "Chuẩn bị lộ trình",
    preparingMessage: "Orchestrator đang kiểm tra và chuẩn bị lộ trình…",
  }),
  language_practice: Object.freeze({
    failureMessage: "Không thể chuẩn bị lượt luyện.",
    prepareButtonLabel: "Bắt đầu luyện trên máy",
    preparingMessage: "Local LLM đang chuẩn bị phản hồi luyện tập…",
  }),
  email_draft: Object.freeze({
    failureMessage: "Không thể chuẩn bị bản nháp email.",
    prepareButtonLabel: "Chuẩn bị bản nháp email",
    preparingMessage: "Orchestrator đang kiểm tra và chuẩn bị bản nháp email…",
  }),
});

const LANGUAGE_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Cloud AI không thể hoàn thành lượt luyện.",
    prepareButtonLabel: "Bắt đầu luyện với Cloud AI",
    preparingMessage: "Cloud AI đang chuẩn bị phản hồi luyện tập…",
  }),
  local: WORKFLOW_PRESENTATIONS.language_practice,
});

const EMAIL_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Cloud AI không thể tạo bản nháp email.",
    prepareButtonLabel: "Soạn bản nháp với Cloud AI",
    preparingMessage: "Cloud AI đang tạo bản nháp email…",
  }),
  local: Object.freeze({
    failureMessage: "Local LLM không thể tạo bản nháp email.",
    prepareButtonLabel: "Soạn bản nháp trên máy",
    preparingMessage: "Local LLM đang tạo bản nháp email…",
  }),
  manual: WORKFLOW_PRESENTATIONS.email_draft,
});

const MENTOR_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Cloud AI không thể tạo lộ trình Mentor.",
    prepareButtonLabel: "Tạo lộ trình với Cloud AI",
    preparingMessage: "Cloud AI đang tạo lộ trình Mentor…",
  }),
  local: Object.freeze({
    failureMessage: "Local LLM không thể tạo lộ trình Mentor.",
    prepareButtonLabel: "Tạo lộ trình trên máy",
    preparingMessage: "Local LLM đang tạo lộ trình Mentor…",
  }),
  manual: WORKFLOW_PRESENTATIONS.learning_plan,
});

export function cloudHandoffPresentation(workflow, executionChannel = "manual") {
  if (workflow === "language_practice") {
    return (
      LANGUAGE_CHANNEL_PRESENTATIONS[executionChannel] ||
      LANGUAGE_CHANNEL_PRESENTATIONS.local
    );
  }
  if (workflow === "email_draft") {
    return (
      EMAIL_CHANNEL_PRESENTATIONS[executionChannel] ||
      EMAIL_CHANNEL_PRESENTATIONS.local
    );
  }
  if (workflow === "learning_plan") {
    return (
      MENTOR_CHANNEL_PRESENTATIONS[executionChannel] ||
      MENTOR_CHANNEL_PRESENTATIONS.local
    );
  }
  return WORKFLOW_PRESENTATIONS[workflow] || DEFAULT_PRESENTATION;
}
