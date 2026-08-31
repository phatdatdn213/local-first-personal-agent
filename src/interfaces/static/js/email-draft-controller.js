import {
  CloudHandoffRequestValidationError,
  buildEmailDraftRequest,
} from "./email-draft-request.js";
import { element } from "./ui.js";

const FIELD_IDS = Object.freeze([
  "cloudRecipient",
  "cloudObjective",
  "cloudConstraints",
]);

export function createEmailDraftController({ setWorkflowStatus } = {}) {
  const showStatus =
    typeof setWorkflowStatus === "function" ? setWorkflowStatus : () => {};
  return Object.freeze({
    workflow: "email_draft",
    buildRequest() {
      return buildEmailDraftRequest({
        constraintsText: element("cloudConstraints").value,
        objective: element("cloudObjective").value,
        recipient: element("cloudRecipient").value,
      });
    },
    clearValidationStatus() {},
    focus() {
      element("cloudObjective").focus();
    },
    handleValidationError(error) {
      if (!(error instanceof CloudHandoffRequestValidationError)) return false;
      showStatus(error.message, "error");
      element(error.field).focus();
      return true;
    },
    localHelp:
      "Đây chỉ là bản nháp để bạn xem; AI không có quyền gửi email.",
    localSubject: "Nội dung bản nháp email",
    reset() {},
    setState({ active, locked }) {
      element("cloudRecipientFields").hidden = !active;
      element("cloudEmailFields").hidden = !active;
      element("cloudRecipient").required = active;
      element("cloudObjective").required = active;
      for (const id of FIELD_IDS) {
        element(id).disabled = locked || !active;
      }
    },
  });
}

export const EMAIL_DRAFT_FIELD_IDS = FIELD_IDS;
