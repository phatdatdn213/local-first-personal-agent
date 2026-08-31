import {
  ResearchFormValidationError,
  buildPublicResearchHandoffRequest,
} from "./research-request-builder.js";
import {
  MentorPlanValidationError,
  buildMentorHandoffRequest,
} from "./mentor-plan-request.js";
import {
  LanguageCoachValidationError,
  buildLanguageCoachHandoffRequest,
} from "./language-coach-request.js";
import {
  CloudHandoffRequestValidationError,
  buildEmailDraftRequest,
} from "./email-draft-request.js";

export function buildCloudHandoffRequest({
  workflow,
  researchValues,
  mentorValues,
  languageCoachValues,
  emailObjective,
  emailConstraintsText,
  emailRecipient,
} = {}) {
  if (workflow === "public_research") {
    return buildPublicResearchHandoffRequest(researchValues);
  }
  if (workflow === "learning_plan") {
    return buildMentorHandoffRequest(mentorValues);
  }
  if (workflow === "language_practice") {
    return buildLanguageCoachHandoffRequest(languageCoachValues);
  }
  if (workflow === "email_draft") {
    return buildEmailDraftRequest({
      constraintsText: emailConstraintsText,
      objective: emailObjective,
      recipient: emailRecipient,
    });
  }
  throw new CloudHandoffRequestValidationError(
    "cloudWorkflow",
    "Loại công việc chưa được hỗ trợ.",
  );
}

export {
  CloudHandoffRequestValidationError,
  LanguageCoachValidationError,
  MentorPlanValidationError,
  ResearchFormValidationError,
};
