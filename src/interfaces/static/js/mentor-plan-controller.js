import {
  MentorPlanValidationError,
  buildMentorHandoffRequest,
} from "./mentor-plan-request.js";
import { element } from "./ui.js";

const FIELD_IDS = Object.freeze([
  "mentorPlanType",
  "mentorTopic",
  "mentorDesiredOutcome",
  "mentorCurrentLevel",
  "mentorWeeks",
  "mentorSessionsPerWeek",
  "mentorMinutesPerSession",
  "mentorApproach",
  "mentorLanguage",
  "mentorBackground",
  "mentorExtraRequirements",
]);

function values() {
  return {
    planType: element("mentorPlanType").value,
    topic: element("mentorTopic").value,
    desiredOutcome: element("mentorDesiredOutcome").value,
    level: element("mentorCurrentLevel").value,
    weeks: element("mentorWeeks").value,
    sessionsPerWeek: element("mentorSessionsPerWeek").value,
    minutesPerSession: element("mentorMinutesPerSession").value,
    approach: element("mentorApproach").value,
    language: element("mentorLanguage").value,
    background: element("mentorBackground").value,
    extraRequirements: element("mentorExtraRequirements").value,
  };
}

export function createMentorPlanController({ setWorkflowStatus } = {}) {
  const showStatus =
    typeof setWorkflowStatus === "function" ? setWorkflowStatus : () => {};
  return Object.freeze({
    workflow: "learning_plan",
    buildRequest() {
      return buildMentorHandoffRequest(values());
    },
    clearValidationStatus() {},
    focus() {
      element("mentorTopic").focus();
    },
    handleValidationError(error) {
      if (!(error instanceof MentorPlanValidationError)) return false;
      showStatus(error.message, "error");
      element(error.field).focus();
      return true;
    },
    localHelp:
      "Lộ trình chỉ là tư vấn; AI không tự tạo việc hoặc thay đổi mục tiêu.",
    localSubject: "Nội dung lộ trình Mentor",
    reset() {},
    setState({ active, locked }) {
      element("cloudMentorFields").hidden = !active;
      for (const id of FIELD_IDS) {
        element(id).disabled = locked || !active;
      }
    },
  });
}

export const MENTOR_PLAN_FIELD_IDS = FIELD_IDS;
