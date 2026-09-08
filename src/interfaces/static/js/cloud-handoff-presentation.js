const DEFAULT_PRESENTATION = Object.freeze({
  failureMessage: "Không thể chuẩn bị yêu cầu.",
  prepareButtonLabel: "Chuẩn bị yêu cầu",
  preparingMessage: "Bộ điều phối đang kiểm tra và chuẩn bị yêu cầu…",
});

const WORKFLOW_PRESENTATIONS = Object.freeze({
  public_research: Object.freeze({
    failureMessage: "Không thể chuẩn bị yêu cầu nghiên cứu.",
    prepareButtonLabel: "Chuẩn bị yêu cầu nghiên cứu",
    preparingMessage: "Bộ điều phối đang kiểm tra yêu cầu tra cứu…",
  }),
  learning_plan: Object.freeze({
    failureMessage: "Không thể chuẩn bị lộ trình.",
    prepareButtonLabel: "Chuẩn bị lộ trình",
    preparingMessage: "Bộ điều phối đang kiểm tra và chuẩn bị lộ trình…",
  }),
  language_practice: Object.freeze({
    failureMessage: "Không thể chuẩn bị lượt luyện.",
    prepareButtonLabel: "Bắt đầu luyện trên máy",
    preparingMessage: "Mô hình trên máy đang chuẩn bị phản hồi luyện tập…",
  }),
  email_draft: Object.freeze({
    failureMessage: "Không thể chuẩn bị bản nháp email.",
    prepareButtonLabel: "Chuẩn bị bản nháp email",
    preparingMessage: "Bộ điều phối đang kiểm tra và chuẩn bị bản nháp email…",
  }),
});

const LANGUAGE_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Dịch vụ bên ngoài không thể hoàn thành lượt luyện.",
    prepareButtonLabel: "Bắt đầu luyện với dịch vụ bên ngoài",
    preparingMessage: "Dịch vụ bên ngoài đang chuẩn bị phản hồi luyện tập…",
  }),
  local: WORKFLOW_PRESENTATIONS.language_practice,
});

const EMAIL_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Dịch vụ bên ngoài không thể tạo bản nháp email.",
    prepareButtonLabel: "Soạn bản nháp với dịch vụ bên ngoài",
    preparingMessage: "Dịch vụ bên ngoài đang tạo bản nháp email…",
  }),
  local: Object.freeze({
    failureMessage: "Mô hình trên máy không thể tạo bản nháp email.",
    prepareButtonLabel: "Soạn bản nháp trên máy",
    preparingMessage: "Mô hình trên máy đang tạo bản nháp email…",
  }),
  manual: WORKFLOW_PRESENTATIONS.email_draft,
});

const MENTOR_CHANNEL_PRESENTATIONS = Object.freeze({
  cloud: Object.freeze({
    failureMessage: "Dịch vụ bên ngoài không thể tạo lộ trình Cố vấn.",
    prepareButtonLabel: "Tạo lộ trình với dịch vụ bên ngoài",
    preparingMessage: "Dịch vụ bên ngoài đang tạo lộ trình Cố vấn…",
  }),
  local: Object.freeze({
    failureMessage: "Mô hình trên máy không thể tạo lộ trình Cố vấn.",
    prepareButtonLabel: "Tạo lộ trình trên máy",
    preparingMessage: "Mô hình trên máy đang tạo lộ trình Cố vấn…",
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
