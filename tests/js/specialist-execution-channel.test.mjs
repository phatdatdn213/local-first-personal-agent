import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/specialist-execution-channel.js",
    import.meta.url,
  ),
  "utf8",
);
const channel = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("normalizes exact local, manual, and cloud availability fields", () => {
  const availability = channel.normalizeSpecialistAvailability({
    api_available: false,
    local_available: true,
    local_workflows: ["language_practice", "language_practice", 42],
    manual_available: true,
  });

  assert.deepEqual(availability, {
    apiAvailable: false,
    localAvailable: true,
    localWorkflows: ["language_practice"],
    manualAvailable: true,
  });
  assert.equal(Object.isFrozen(availability), true);
  assert.equal(Object.isFrozen(availability.localWorkflows), true);
});

test("freezes an explicit workflow and channel capability registry", () => {
  assert.deepEqual(
    channel.specialistWorkflowCapability("language_practice"),
    {
      defaultChannel: "local",
      channels: ["local", "cloud"],
    },
  );
  assert.deepEqual(
    channel.specialistWorkflowCapability("public_research"),
    {
      defaultChannel: "manual",
      channels: ["manual"],
    },
  );
  assert.equal(Object.isFrozen(channel.SpecialistWorkflowCapabilities), true);
  assert.equal(
    Object.isFrozen(
      channel.SpecialistWorkflowCapabilities.learning_plan.channels,
    ),
    true,
  );
});

test("rejects response channel drift against workflow and restored expectation", () => {
  assert.equal(
    channel.validateSpecialistExecutionChannel(
      "language_practice",
      "local",
      "local",
    ),
    "local",
  );
  assert.throws(
    () =>
      channel.validateSpecialistExecutionChannel(
        "language_practice",
        "cloud",
        "local",
      ),
    /cách xử lý khác/iu,
  );
  assert.throws(
    () =>
      channel.validateSpecialistExecutionChannel(
        "language_practice",
        "manual",
      ),
    /cách xử lý khác/iu,
  );
  assert.throws(
    () =>
      channel.validateSpecialistExecutionChannel(
        "public_research",
        "local",
      ),
    /cách xử lý khác/iu,
  );
});

test("Language Coach defaults to local and never exposes manual fallback", () => {
  const availability = channel.normalizeSpecialistAvailability({
    api_available: true,
    local_available: true,
    local_workflows: ["language_practice"],
    manual_available: true,
  });

  assert.equal(
    channel.executionChannelForWorkflow("language_practice", "manual"),
    "local",
  );
  assert.equal(
    channel.isExecutionChannelAvailable(
      "language_practice",
      "manual",
      availability,
    ),
    false,
  );
  assert.equal(
    channel.isExecutionChannelAvailable(
      "language_practice",
      "local",
      availability,
    ),
    true,
  );
  assert.equal(
    channel.isExecutionChannelAvailable(
      "language_practice",
      "cloud",
      availability,
    ),
    true,
  );
});

test("Local Mentor exposes independent local and manual choices", () => {
  const availability = channel.normalizeSpecialistAvailability({
    api_available: false,
    local_available: true,
    local_workflows: ["learning_plan"],
    manual_available: true,
  });

  assert.equal(
    channel.isExecutionChannelAvailable(
      "learning_plan",
      "local",
      availability,
    ),
    true,
  );
  assert.equal(
    channel.isExecutionChannelAvailable(
      "language_practice",
      "cloud",
      availability,
    ),
    false,
  );
  assert.equal(
    channel.isExecutionChannelAvailable(
      "learning_plan",
      "manual",
      availability,
    ),
    true,
  );
  assert.equal(
    channel.executionChannelRequiresPublicConfirmation("local"),
    false,
  );
  assert.equal(
    channel.executionChannelRequiresPublicConfirmation("cloud"),
    true,
  );
});

test("Email Draft exposes independent local and manual choices", () => {
  const availability = channel.normalizeSpecialistAvailability({
    api_available: false,
    local_available: true,
    local_workflows: ["email_draft", "language_practice"],
    manual_available: true,
  });

  assert.equal(
    channel.executionChannelForWorkflow("email_draft", "local"),
    "local",
  );
  assert.equal(
    channel.executionChannelForWorkflow("email_draft", "manual"),
    "manual",
  );
  assert.equal(
    channel.isExecutionChannelAvailable("email_draft", "local", availability),
    true,
  );
  assert.equal(
    channel.isExecutionChannelAvailable("email_draft", "manual", availability),
    true,
  );
  assert.equal(
    channel.isExecutionChannelAvailable("email_draft", "cloud", availability),
    false,
  );
});
