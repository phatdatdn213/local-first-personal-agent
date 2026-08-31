export const SpecialistExecutionChannel = Object.freeze({
  CLOUD: "cloud",
  LOCAL: "local",
  MANUAL: "manual",
});

export const SpecialistWorkflowCapabilities = Object.freeze({
  email_draft: Object.freeze({
    defaultChannel: SpecialistExecutionChannel.LOCAL,
    channels: Object.freeze([
      SpecialistExecutionChannel.LOCAL,
      SpecialistExecutionChannel.MANUAL,
      SpecialistExecutionChannel.CLOUD,
    ]),
  }),
  language_practice: Object.freeze({
    defaultChannel: SpecialistExecutionChannel.LOCAL,
    channels: Object.freeze([
      SpecialistExecutionChannel.LOCAL,
      SpecialistExecutionChannel.CLOUD,
    ]),
  }),
  learning_plan: Object.freeze({
    defaultChannel: SpecialistExecutionChannel.LOCAL,
    channels: Object.freeze([
      SpecialistExecutionChannel.LOCAL,
      SpecialistExecutionChannel.MANUAL,
      SpecialistExecutionChannel.CLOUD,
    ]),
  }),
  public_research: Object.freeze({
    defaultChannel: SpecialistExecutionChannel.MANUAL,
    channels: Object.freeze([SpecialistExecutionChannel.MANUAL]),
  }),
});
const EMPTY_AVAILABILITY = Object.freeze({
  apiAvailable: false,
  localAvailable: false,
  localWorkflows: Object.freeze([]),
  manualAvailable: false,
});

function safeLocalWorkflows(value) {
  if (!Array.isArray(value)) return Object.freeze([]);
  return Object.freeze(
    [...new Set(value.filter((item) => typeof item === "string" && item))],
  );
}

export function normalizeSpecialistAvailability(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return EMPTY_AVAILABILITY;
  }
  return Object.freeze({
    apiAvailable: value.api_available === true,
    localAvailable: value.local_available === true,
    localWorkflows: safeLocalWorkflows(value.local_workflows),
    manualAvailable: value.manual_available === true,
  });
}

export function specialistWorkflowCapability(workflow) {
  return (
    SpecialistWorkflowCapabilities[workflow] ||
    SpecialistWorkflowCapabilities.public_research
  );
}

export function executionChannelForWorkflow(workflow, selectedChannel) {
  const capability = specialistWorkflowCapability(workflow);
  return capability.channels.includes(selectedChannel)
    ? selectedChannel
    : capability.defaultChannel;
}

export function isExecutionChannelAvailable(
  workflow,
  executionChannel,
  availability,
) {
  const safeAvailability = availability || EMPTY_AVAILABILITY;
  const capability = specialistWorkflowCapability(workflow);
  if (!capability.channels.includes(executionChannel)) return false;
  if (executionChannel === SpecialistExecutionChannel.LOCAL) {
    return (
      safeAvailability.localAvailable === true &&
      safeAvailability.localWorkflows?.includes(workflow) === true
    );
  }
  if (executionChannel === SpecialistExecutionChannel.CLOUD) {
    return safeAvailability.apiAvailable === true;
  }
  return (
    executionChannel === SpecialistExecutionChannel.MANUAL &&
    safeAvailability.manualAvailable === true
  );
}

export function executionChannelRequiresPublicConfirmation(executionChannel) {
  return executionChannel !== SpecialistExecutionChannel.LOCAL;
}

export function validateSpecialistExecutionChannel(
  workflow,
  responseChannel,
  expectedChannel = null,
) {
  const capability = specialistWorkflowCapability(workflow);
  if (
    !capability.channels.includes(responseChannel) ||
    (expectedChannel && responseChannel !== expectedChannel)
  ) {
    throw new Error(
      "Orchestrator trả về cách xử lý khác với lựa chọn của bạn. Không có kết quả nào được tự động chấp nhận.",
    );
  }
  return responseChannel;
}

export const emptySpecialistAvailability = EMPTY_AVAILABILITY;
