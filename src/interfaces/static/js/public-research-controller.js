import {
  ResearchFormValidationError,
  buildPublicResearchHandoffRequest,
} from "./research-request-builder.js";
import { element } from "./ui.js";

export function createPublicResearchController({
  researchForm,
  setResearchStatus,
  setWorkflowStatus,
} = {}) {
  if (!researchForm || typeof researchForm.values !== "function") {
    throw new TypeError("Public Research cần exact research form controller.");
  }
  const showResearchStatus =
    typeof setResearchStatus === "function" ? setResearchStatus : () => {};
  const showWorkflowStatus =
    typeof setWorkflowStatus === "function" ? setWorkflowStatus : () => {};

  return Object.freeze({
    workflow: "public_research",
    buildRequest() {
      return buildPublicResearchHandoffRequest(researchForm.values());
    },
    clearValidationStatus() {
      if (element("researchDynamicFieldsStatus").dataset.kind === "error") {
        showResearchStatus("");
      }
    },
    focus() {
      researchForm.focus();
    },
    focusField(field) {
      return researchForm.focusField(field);
    },
    handleValidationError(error) {
      if (!(error instanceof ResearchFormValidationError)) return false;
      const firstError = error.errors[0];
      showWorkflowStatus(firstError.message, "error");
      showResearchStatus(firstError.message, "error");
      researchForm.focusField(firstError.field);
      return true;
    },
    localHelp: "",
    localSubject: "",
    reset() {
      researchForm.reset();
    },
    setState({ active, locked }) {
      element("cloudResearchFields").hidden = !active;
      researchForm.setDisabled(locked || !active);
    },
    setValues(value) {
      researchForm.setValues(value);
    },
    values() {
      return researchForm.values();
    },
  });
}
