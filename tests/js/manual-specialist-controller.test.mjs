import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

let source = await readFile(
  new URL(
    "../../src/interfaces/static/js/manual-specialist-controller.js",
    import.meta.url,
  ),
  "utf8",
);
source = source
  .replace(
    '"./api.js"',
    stub("export const api = (...args) => globalThis.__manualTest.api(...args);"),
  )
  .replace(
    '"./cloud-handoff-copy.js"',
    stub("export const copyCompleteCloudPrompt = async () => {};"),
  )
  .replace(
    '"./cloud-prompt-preview.js"',
    stub("export const parseCloudPromptPreview = () => true;"),
  )
  .replace(
    '"./cloud-handoff-state.js"',
    stub(`
      export const activeCloudExecutionId = () => globalThis.__manualTest.executionId;
      export const rememberSpecialistExecution = (...args) => {
        globalThis.__manualTest.events.push(["remember", ...args]);
      };
    `),
  )
  .replace(
    '"./specialist-execution-channel.js"',
    stub("export const SpecialistExecutionChannel = Object.freeze({MANUAL: 'manual'});"),
  )
  .replace('"./feedback.js"', stub("export const showToast = () => {};"))
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.__manualTest.elements.get(id);"),
  );
const manual = await import(dataModule(source));

class FakeElement {
  constructor(value = "") {
    this.disabled = false;
    this.focused = false;
    this.open = false;
    this.value = value;
  }

  focus() {
    this.focused = true;
  }

  select() {}
}

function operationGate() {
  let active = false;
  return {
    active: () => active,
    begin() {
      if (active) return false;
      active = true;
      return true;
    },
    finish() {
      active = false;
    },
  };
}

function harness({ manualAvailable = true, validationError = null } = {}) {
  const calls = [];
  const events = [];
  const failures = [];
  const locked = [];
  const elements = new Map([
    ["cloudResultInput", new FakeElement('{"answer":"bounded"}')],
    ["cloudPromptOutput", new FakeElement("prompt")],
    ["copyCloudPromptButton", new FakeElement()],
    ["cloudTechnicalContract", new FakeElement()],
  ]);
  globalThis.__manualTest = {
    api(path, options) {
      calls.push({ options, path });
      return Promise.resolve({
        execution_channel: "manual",
        execution_id: "b".repeat(32),
        state: "completed",
        workflow: "email_draft",
      });
    },
    elements,
    events,
    executionId: "a".repeat(32),
  };
  const controller = manual.createManualSpecialistController({
    applySnapshot(...args) {
      events.push(["apply", ...args]);
    },
    availability: () => ({ manualAvailable }),
    handleFailure(...args) {
      failures.push(args);
    },
    operationGate: operationGate(),
    setLocked(value) {
      locked.push(value);
    },
    setStatus(...args) {
      events.push(["status", ...args]);
    },
    validateSnapshot(...args) {
      events.push(["validate", ...args]);
      if (validationError) throw validationError;
      return "manual";
    },
  });
  return { calls, controller, elements, events, failures, locked };
}

test("imports one manual result only after the canonical channel validator", async () => {
  const { calls, controller, elements, events, failures } = harness();

  await controller.submitResult();

  assert.equal(calls.length, 1);
  assert.equal(
    calls[0].path,
    `/orchestrator/cloud/handoffs/${"a".repeat(32)}/result`,
  );
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    raw_result: '{"answer":"bounded"}',
  });
  assert.deepEqual(
    events.filter(([name]) => ["validate", "remember", "apply"].includes(name))
      .map(([name]) => name),
    ["validate", "remember", "apply"],
  );
  assert.equal(elements.get("cloudResultInput").value, "");
  assert.deepEqual(failures, []);
});

test("canonical rejection preserves input and never renders or remembers it", async () => {
  const failure = new Error("canonical result invalid");
  const { controller, elements, events, failures } = harness({
    validationError: failure,
  });

  await controller.submitResult();

  assert.equal(elements.get("cloudResultInput").value, '{"answer":"bounded"}');
  assert.deepEqual(
    events.filter(([name]) => ["remember", "apply"].includes(name)),
    [],
  );
  assert.equal(failures.length, 1);
  assert.equal(failures[0][0], failure);
});

test("unavailable Manual channel performs no request or implicit fallback", async () => {
  const { calls, controller, events } = harness({ manualAvailable: false });

  await controller.submitResult();

  assert.equal(calls.length, 0);
  assert.deepEqual(events, []);
});
