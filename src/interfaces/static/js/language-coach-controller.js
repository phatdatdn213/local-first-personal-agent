import {
  getLanguageCoachLanguage,
  listLanguageCoachLanguages,
} from "./language-coach-registry.js";
import {
  LanguageCoachValidationError,
  buildLanguageCoachHandoffRequest,
} from "./language-coach-request.js";
import { element } from "./ui.js";

const FIELD_IDS = Object.freeze([
  "languageCoachTargetLanguage",
  "languageCoachProficiencyLevel",
  "languageCoachMode",
  "languageCoachTopic",
  "languageCoachLearnerInput",
  "languageCoachCorrectionStyle",
  "languageCoachExplanationLanguage",
  "languageCoachReplyLength",
  "languageCoachContext",
  "languageCoachExtraRequirements",
]);

function values() {
  return {
    targetLanguage: element("languageCoachTargetLanguage").value,
    proficiencyLevel: element("languageCoachProficiencyLevel").value,
    mode: element("languageCoachMode").value,
    topic: element("languageCoachTopic").value,
    learnerInput: element("languageCoachLearnerInput").value,
    correctionStyle: element("languageCoachCorrectionStyle").value,
    explanationLanguage: element("languageCoachExplanationLanguage").value,
    replyLength: element("languageCoachReplyLength").value,
    context: element("languageCoachContext").value,
    extraRequirements: element("languageCoachExtraRequirements").value,
  };
}

function validProfile(profile) {
  if (
    !profile ||
    typeof profile !== "object" ||
    typeof profile.id !== "string" ||
    !profile.id ||
    typeof profile.label !== "string" ||
    !profile.label ||
    typeof profile.targetName !== "string" ||
    !profile.targetName ||
    typeof profile.levelFramework?.id !== "string" ||
    !profile.levelFramework.id ||
    typeof profile.levelFramework?.label !== "string" ||
    !profile.levelFramework.label ||
    !Array.isArray(profile.levels) ||
    !profile.levels.length
  ) {
    return false;
  }
  const levelIds = new Set();
  for (const level of profile.levels) {
    if (
      !level ||
      typeof level.id !== "string" ||
      !level.id ||
      levelIds.has(level.id) ||
      typeof level.label !== "string" ||
      !level.label ||
      typeof level.description !== "string" ||
      !level.description
    ) {
      return false;
    }
    levelIds.add(level.id);
  }
  return true;
}

function safeProfiles(profiles) {
  const accepted = [];
  const ids = new Set();
  for (const profile of Array.isArray(profiles) ? profiles : []) {
    if (!validProfile(profile) || ids.has(profile.id)) continue;
    accepted.push(profile);
    ids.add(profile.id);
  }
  if (!accepted.length) {
    const english = getLanguageCoachLanguage("en");
    if (validProfile(english)) accepted.push(english);
  }
  return Object.freeze(accepted);
}

function replaceOptions(select, options) {
  const documentReference = select?.ownerDocument || document;
  const nodes = options.map(({ id, label }) => {
    const option = documentReference.createElement("option");
    option.value = id;
    option.textContent = label;
    return option;
  });
  select.replaceChildren(...nodes);
  select.value = options[0]?.id || "";
}

export function populateLanguageCoachTargetOptions({
  profiles = listLanguageCoachLanguages(),
  select = element("languageCoachTargetLanguage"),
} = {}) {
  const accepted = safeProfiles(profiles);
  replaceOptions(select, accepted);
  return accepted;
}

export function populateLanguageCoachLevelOptions({
  frameworkLabel = element("languageCoachLevelFramework"),
  profile,
  select = element("languageCoachProficiencyLevel"),
} = {}) {
  const accepted = validProfile(profile) ? profile : null;
  frameworkLabel.textContent = accepted?.levelFramework.label || "";
  replaceOptions(
    select,
    accepted?.levels.map((level) => ({
      id: level.id,
      label: `${level.label} — ${level.description}`,
    })) || [],
  );
  return accepted?.levels[0] || null;
}

export function createLanguageCoachController({
  onStateChange,
  setWorkflowStatus,
} = {}) {
  const notifyStateChange =
    typeof onStateChange === "function" ? onStateChange : () => {};
  const showStatus =
    typeof setWorkflowStatus === "function" ? setWorkflowStatus : () => {};
  const profiles = populateLanguageCoachTargetOptions();

  function applyProfile() {
    const profile = profiles.find(
      (item) => item.id === element("languageCoachTargetLanguage").value,
    );
    populateLanguageCoachLevelOptions({ profile });
  }

  applyProfile();
  element("languageCoachMode").addEventListener("change", notifyStateChange);
  element("languageCoachTargetLanguage").addEventListener("change", () => {
    applyProfile();
    notifyStateChange();
  });

  return Object.freeze({
    workflow: "language_practice",
    buildRequest() {
      return buildLanguageCoachHandoffRequest(values());
    },
    clearValidationStatus() {},
    focus() {
      element("languageCoachTopic").focus();
    },
    handleValidationError(error) {
      if (!(error instanceof LanguageCoachValidationError)) return false;
      showStatus(error.message, "error");
      element(error.field).focus();
      return true;
    },
    localHelp:
      "Phản hồi luyện ngoại ngữ chỉ là tư vấn; AI không được thực hiện hành động trên hệ thống.",
    localSubject: "Nội dung luyện ngoại ngữ",
    reset() {
      applyProfile();
    },
    setState({ active, locked }) {
      element("cloudLanguageCoachFields").hidden = !active;
      for (const id of FIELD_IDS) {
        element(id).disabled = locked || !active;
      }
      element("languageCoachLearnerInput").required =
        active && element("languageCoachMode").value === "grammar_focus";
    },
  });
}

export const LANGUAGE_COACH_FIELD_IDS = FIELD_IDS;
