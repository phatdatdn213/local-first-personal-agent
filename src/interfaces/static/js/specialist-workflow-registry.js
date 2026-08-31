const WORKFLOW_IDS = Object.freeze([
  "public_research",
  "learning_plan",
  "language_practice",
  "email_draft",
]);

export function createSpecialistWorkflowRegistry(controllers) {
  if (!controllers || typeof controllers !== "object") {
    throw new TypeError("Specialist workflow controllers are required.");
  }
  const handlers = new Map();
  for (const workflow of WORKFLOW_IDS) {
    const handler = controllers[workflow];
    if (
      handler?.workflow !== workflow ||
      typeof handler.buildRequest !== "function" ||
      typeof handler.setState !== "function" ||
      typeof handler.handleValidationError !== "function"
    ) {
      throw new TypeError(`Specialist workflow ${workflow} is not exact.`);
    }
    handlers.set(workflow, handler);
  }
  if (Object.keys(controllers).some((key) => !WORKFLOW_IDS.includes(key))) {
    throw new TypeError("Unknown specialist workflow controller.");
  }

  return Object.freeze({
    get(workflow) {
      const handler = handlers.get(workflow);
      if (!handler) throw new RangeError("Specialist workflow is unsupported.");
      return handler;
    },
    setSelection(workflow, { locked = false } = {}) {
      const selected = handlers.get(workflow);
      if (!selected) throw new RangeError("Specialist workflow is unsupported.");
      for (const [candidate, handler] of handlers) {
        handler.setState({ active: candidate === workflow, locked });
      }
      return selected;
    },
    values() {
      return Object.freeze(WORKFLOW_IDS.map((workflow) => handlers.get(workflow)));
    },
  });
}

export const specialistWorkflowIds = WORKFLOW_IDS;
