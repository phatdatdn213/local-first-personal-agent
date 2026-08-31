const OBJECTIVE_LIMIT = 1_200;
const RECIPIENT_LIMIT = 300;

export class CloudHandoffRequestValidationError extends Error {
  constructor(field, message) {
    super(message);
    this.name = "CloudHandoffRequestValidationError";
    this.field = field;
  }
}

function emailConstraints(value) {
  const constraints = String(value || "")
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
  if (constraints.length > 8 || constraints.some((item) => item.length > 500)) {
    throw new CloudHandoffRequestValidationError(
      "cloudConstraints",
      "Chỉ dùng tối đa 8 yêu cầu bổ sung, mỗi dòng không quá 500 ký tự.",
    );
  }
  return constraints;
}

function emailRecipient(value) {
  const recipient = String(value || "").trim();
  if (!recipient) {
    throw new CloudHandoffRequestValidationError(
      "cloudRecipient",
      "Hãy nhập người nhận cho bản nháp email.",
    );
  }
  if (recipient.length > RECIPIENT_LIMIT) {
    throw new CloudHandoffRequestValidationError(
      "cloudRecipient",
      "Người nhận không được vượt quá 300 ký tự.",
    );
  }
  return recipient;
}

export function buildEmailDraftRequest({
  objective: objectiveValue,
  constraintsText,
  recipient: recipientValue,
} = {}) {
  const objective = String(objectiveValue || "").trim();
  if (!objective) {
    throw new CloudHandoffRequestValidationError(
      "cloudObjective",
      "Hãy nhập mục tiêu của bản nháp email.",
    );
  }
  if (objective.length > OBJECTIVE_LIMIT) {
    throw new CloudHandoffRequestValidationError(
      "cloudObjective",
      "Mục tiêu không được vượt quá 1.200 ký tự.",
    );
  }
  return Object.freeze({
    workflow: "email_draft",
    objective,
    constraints: Object.freeze(emailConstraints(constraintsText)),
    recipient: emailRecipient(recipientValue),
  });
}

export const EMAIL_DRAFT_LIMITS = Object.freeze({
  constraintLength: 500,
  constraints: 8,
  objective: OBJECTIVE_LIMIT,
  recipient: RECIPIENT_LIMIT,
});
