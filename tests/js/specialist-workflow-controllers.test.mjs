import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

async function controller(name, replacements) {
  let source = await readFile(
    new URL(`../../src/interfaces/static/js/${name}`, import.meta.url),
    "utf8",
  );
  for (const [specifier, replacement] of replacements) {
    source = source.replace(specifier, replacement);
  }
  return import(dataModule(source));
}

const uiStub = stub(
  "export const element = (id) => globalThis.__workflowControllerTest.get(id);",
);
const email = await controller("email-draft-controller.js", [
  [
    '"./email-draft-request.js"',
    stub(`
      export class CloudHandoffRequestValidationError extends Error {
        constructor(field, message) { super(message); this.field = field; }
      }
      globalThis.__emailValidationError = CloudHandoffRequestValidationError;
      export const buildEmailDraftRequest = (value) => {
        globalThis.__workflowBuild = value; return {workflow: "email_draft"};
      };
    `),
  ],
  ['"./ui.js"', uiStub],
]);
const mentor = await controller("mentor-plan-controller.js", [
  [
    '"./mentor-plan-request.js"',
    stub(`
      export class MentorPlanValidationError extends Error {
        constructor(field, message) { super(message); this.field = field; }
      }
      export const buildMentorHandoffRequest = (value) => {
        globalThis.__workflowBuild = value; return {workflow: "learning_plan"};
      };
    `),
  ],
  ['"./ui.js"', uiStub],
]);
const language = await controller("language-coach-controller.js", [
  [
    '"./language-coach-registry.js"',
    stub(`
      const profile = Object.freeze({
        id: "en", label: "English", targetName: "tiếng Anh",
        levelFramework: Object.freeze({id: "cefr", label: "CEFR"}),
        levels: Object.freeze([Object.freeze({id: "a2", label: "A2", description: "sơ cấp"})]),
      });
      export const getLanguageCoachLanguage = (id) => id === "en" ? profile : null;
      export const listLanguageCoachLanguages = () => Object.freeze([profile]);
    `),
  ],
  [
    '"./language-coach-request.js"',
    stub(`
      export class LanguageCoachValidationError extends Error {
        constructor(field, message) { super(message); this.field = field; }
      }
      export const buildLanguageCoachHandoffRequest = (value) => {
        globalThis.__workflowBuild = value; return {workflow: "language_practice"};
      };
    `),
  ],
  ['"./ui.js"', uiStub],
]);
const research = await controller("public-research-controller.js", [
  [
    '"./research-request-builder.js"',
    stub(`
      export class ResearchFormValidationError extends Error {
        constructor(errors) { super(errors[0].message); this.errors = errors; }
      }
      export const buildPublicResearchHandoffRequest = (value) => {
        globalThis.__workflowBuild = value; return {workflow: "public_research"};
      };
    `),
  ],
  ['"./ui.js"', uiStub],
]);

class FakeElement {
  constructor(value = "") {
    this.children = [];
    this.dataset = {};
    this.disabled = false;
    this.focused = false;
    this.hidden = false;
    this.listeners = new Map();
    this.ownerDocument = {
      createElement: () => new FakeElement(),
    };
    this.required = false;
    this.textContent = "";
    this.value = value;
  }

  addEventListener(type, listener) {
    this.listeners.set(type, listener);
  }

  focus() {
    this.focused = true;
  }

  replaceChildren(...children) {
    this.children = children;
  }
}

function install(ids) {
  const elements = new Map(ids.map((id) => [id, new FakeElement(id)]));
  globalThis.__workflowControllerTest = elements;
  globalThis.__workflowBuild = null;
  return elements;
}

test("Email Draft controller owns only Email fields and exact request input", () => {
  const elements = install([
    "cloudConstraints",
    "cloudEmailFields",
    "cloudObjective",
    "cloudRecipient",
    "cloudRecipientFields",
  ]);
  elements.get("cloudObjective").value = "Draft objective";
  elements.get("cloudConstraints").value = "Short";
  elements.get("cloudRecipient").value = "An";
  const statuses = [];
  const value = email.createEmailDraftController({
    setWorkflowStatus: (...args) => statuses.push(args),
  });

  value.setState({ active: true, locked: false });
  assert.deepEqual(value.buildRequest(), { workflow: "email_draft" });
  assert.deepEqual(globalThis.__workflowBuild, {
    constraintsText: "Short",
    objective: "Draft objective",
    recipient: "An",
  });
  assert.equal(elements.get("cloudObjective").required, true);
  const error = new globalThis.__emailValidationError(
    "cloudObjective",
    "invalid",
  );
  assert.equal(value.handleValidationError(error), true);
  assert.equal(elements.get("cloudObjective").focused, true);
  assert.deepEqual(statuses, [["invalid", "error"]]);
});

test("Mentor controller maps exact fields without Todo or Project action", () => {
  const ids = ["cloudMentorFields", ...mentor.MENTOR_PLAN_FIELD_IDS];
  const elements = install(ids);
  for (const id of mentor.MENTOR_PLAN_FIELD_IDS) elements.get(id).value = id;
  const value = mentor.createMentorPlanController();

  value.setState({ active: true, locked: false });
  assert.deepEqual(value.buildRequest(), { workflow: "learning_plan" });
  assert.deepEqual(Object.keys(globalThis.__workflowBuild), [
    "planType",
    "topic",
    "desiredOutcome",
    "level",
    "weeks",
    "sessionsPerWeek",
    "minutesPerSession",
    "approach",
    "language",
    "background",
    "extraRequirements",
  ]);
  assert.equal("todo" in globalThis.__workflowBuild, false);
  assert.equal("project" in globalThis.__workflowBuild, false);
});

test("Language Coach controller owns registry/profile and conditional field state", () => {
  const ids = [
    "cloudLanguageCoachFields",
    "languageCoachLevelFramework",
    ...language.LANGUAGE_COACH_FIELD_IDS,
  ];
  const elements = install(ids);
  elements.get("languageCoachMode").value = "grammar_focus";
  const value = language.createLanguageCoachController();

  value.setState({ active: true, locked: false });
  assert.equal(elements.get("languageCoachTargetLanguage").value, "en");
  assert.equal(elements.get("languageCoachProficiencyLevel").value, "a2");
  assert.equal(elements.get("languageCoachLevelFramework").textContent, "CEFR");
  assert.equal(elements.get("languageCoachLearnerInput").required, true);
  assert.deepEqual(value.buildRequest(), { workflow: "language_practice" });
  assert.deepEqual(Object.keys(globalThis.__workflowBuild), [
    "targetLanguage",
    "proficiencyLevel",
    "mode",
    "topic",
    "learnerInput",
    "correctionStyle",
    "explanationLanguage",
    "replyLength",
    "context",
    "extraRequirements",
  ]);
});

test("Public Research controller delegates only to its exact dynamic form", () => {
  const elements = install(["cloudResearchFields", "researchDynamicFieldsStatus"]);
  const calls = [];
  const form = {
    focus: () => calls.push("focus"),
    focusField: (field) => calls.push(["focusField", field]),
    reset: () => calls.push("reset"),
    setDisabled: (value) => calls.push(["disabled", value]),
    setValues: (value) => calls.push(["setValues", value]),
    values: () => ({ topic: "bounded" }),
  };
  const value = research.createPublicResearchController({ researchForm: form });

  value.setState({ active: true, locked: false });
  assert.deepEqual(value.buildRequest(), { workflow: "public_research" });
  assert.deepEqual(globalThis.__workflowBuild, { topic: "bounded" });
  assert.deepEqual(calls, [["disabled", false]]);
  assert.equal(elements.get("cloudResearchFields").hidden, false);
});
