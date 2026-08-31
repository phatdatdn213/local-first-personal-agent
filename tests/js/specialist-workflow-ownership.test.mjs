import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function source(name) {
  return readFile(
    new URL(`../../src/interfaces/static/js/${name}`, import.meta.url),
    "utf8",
  );
}

test("facade coordinates exact controllers without owning their form fields", async () => {
  const facade = await source("cloud-handoff.js");
  for (const moduleName of [
    "email-draft-controller.js",
    "language-coach-controller.js",
    "mentor-plan-controller.js",
    "public-research-controller.js",
    "manual-specialist-controller.js",
    "specialist-workflow-registry.js",
  ]) {
    assert.match(facade, new RegExp(`from "\\./${moduleName}"`, "u"));
  }
  for (const fieldId of [
    "cloudObjective",
    "mentorTopic",
    "languageCoachTopic",
    "researchDynamicFieldsStatus",
  ]) {
    assert.doesNotMatch(facade, new RegExp(`element\\("${fieldId}"\\)`, "u"));
  }
  assert.doesNotMatch(facade, /buildCloudHandoffRequest/u);
});

test("each workflow controller is bound to only its exact request builder", async () => {
  const contracts = [
    ["email-draft-controller.js", "email-draft-request.js"],
    ["language-coach-controller.js", "language-coach-request.js"],
    ["mentor-plan-controller.js", "mentor-plan-request.js"],
    ["public-research-controller.js", "research-request-builder.js"],
  ];
  for (const [controller, request] of contracts) {
    const value = await source(controller);
    assert.match(value, new RegExp(`from "\\./${request}"`, "u"));
    assert.doesNotMatch(value, /from "\.\/api\.js"/u);
    assert.doesNotMatch(value, /\/approvals|\/todos|\/projects|\/send/u);
  }
});

test("result facade delegates to four exact literal-text views", async () => {
  const view = await source("cloud-handoff-view.js");
  for (const moduleName of [
    "email-draft-view.js",
    "language-coach-view.js",
    "mentor-plan-view.js",
    "public-research-view.js",
  ]) {
    assert.match(view, new RegExp(`from "\\./${moduleName}"`, "u"));
  }
  assert.doesNotMatch(view, /innerHTML|insertAdjacentHTML|eval\(/u);
});
