import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-workflow-registry.js",
    import.meta.url,
  ),
  "utf8",
);
const registryModule = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function handler(workflow, events) {
  return Object.freeze({
    workflow,
    buildRequest() {
      return { workflow };
    },
    handleValidationError() {
      return false;
    },
    setState(value) {
      events.push([workflow, value]);
    },
  });
}

function exactControllers(events) {
  return Object.fromEntries(
    registryModule.specialistWorkflowIds.map((workflow) => [
      workflow,
      handler(workflow, events),
    ]),
  );
}

test("registers only four exact specialist workflow handlers", () => {
  const events = [];
  const controllers = exactControllers(events);
  const registry = registryModule.createSpecialistWorkflowRegistry(controllers);

  assert.deepEqual(registryModule.specialistWorkflowIds, [
    "public_research",
    "learning_plan",
    "language_practice",
    "email_draft",
  ]);
  for (const workflow of registryModule.specialistWorkflowIds) {
    assert.equal(registry.get(workflow), controllers[workflow]);
  }
  assert.throws(() => registry.get("generic_ai"), /unsupported/iu);
});

test("selection coordinates state but builds only through the selected handler", () => {
  const events = [];
  const registry = registryModule.createSpecialistWorkflowRegistry(
    exactControllers(events),
  );

  const selected = registry.setSelection("learning_plan", { locked: true });

  assert.deepEqual(selected.buildRequest(), { workflow: "learning_plan" });
  assert.deepEqual(events, [
    ["public_research", { active: false, locked: true }],
    ["learning_plan", { active: true, locked: true }],
    ["language_practice", { active: false, locked: true }],
    ["email_draft", { active: false, locked: true }],
  ]);
});

test("rejects missing, widened, or cross-bound workflow handlers", () => {
  const events = [];
  const missing = exactControllers(events);
  delete missing.email_draft;
  assert.throws(
    () => registryModule.createSpecialistWorkflowRegistry(missing),
    /email_draft.*not exact/iu,
  );

  const widened = {
    ...exactControllers(events),
    generic_ai: handler("generic_ai", events),
  };
  assert.throws(
    () => registryModule.createSpecialistWorkflowRegistry(widened),
    /unknown specialist workflow/iu,
  );
});
