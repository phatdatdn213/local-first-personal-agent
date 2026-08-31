const TASK_MARKER = "\nTASK_JSON\n";
const RESPONSE_RULES_MARKER = "\nRESPONSE_RULES\n";
const MAX_PROMPT_LENGTH = 80_000;
const MAX_OBJECTIVE_LENGTH = 1_200;
const MAX_CONSTRAINTS = 8;
const MAX_CONSTRAINT_LENGTH = 500;
const MAX_TASK_LENGTH = 48_000;
const MAX_DEPENDENCY_RESULTS = 4;
const MAX_DEPENDENCY_CONTEXT_BYTES = 12_000;
const STEP_ID_PATTERN = /^s[1-4]$/;
const HEX_64_PATTERN = /^[0-9a-f]{64}$/;

const CAPABILITIES = new Map([
  [
    "public_research",
    {
      action: "read",
      label: "Nghiên cứu thông tin công khai",
    },
  ],
  [
    "email_draft",
    {
      action: "draft",
      label: "Soạn bản nháp email",
    },
  ],
  [
    "learning_plan",
    {
      action: "draft",
      label: "Người hướng dẫn — lập lộ trình học/nghiên cứu",
    },
  ],
  [
    "language_coaching",
    {
      action: "draft",
      label: "Huấn luyện ngoại ngữ",
    },
  ],
]);

function hasExactlyOneMarker(value, marker) {
  const first = value.indexOf(marker);
  return first >= 0 && value.indexOf(marker, first + marker.length) < 0
    ? first
    : -1;
}

function isPlainObject(value) {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.getPrototypeOf(value) === Object.prototype
  );
}

function validReferenceDate(value) {
  if (value === undefined) return true;
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

function utf8Length(value) {
  if (typeof TextEncoder !== "function") return -1;
  try {
    return new TextEncoder().encode(value).length;
  } catch (_) {
    return -1;
  }
}

function printableDependencyOutput(value) {
  if (typeof value !== "string") return false;
  for (const character of value) {
    const codePoint = character.codePointAt(0);
    if (
      codePoint === undefined ||
      (codePoint < 32 && character !== "\n" && character !== "\t") ||
      (codePoint >= 0xd800 && codePoint <= 0xdfff)
    ) {
      return false;
    }
  }
  return true;
}

function dependencyResultCount(value) {
  if (value === undefined) return 0;
  if (
    !Array.isArray(value) ||
    value.length < 1 ||
    value.length > MAX_DEPENDENCY_RESULTS
  ) {
    return -1;
  }
  const expectedKeys = new Set([
    "step_id",
    "classification",
    "output",
    "output_fingerprint",
    "provenance_fingerprint",
    "truncated",
  ]);
  const seenStepIds = new Set();
  let totalOutputBytes = 0;
  for (const item of value) {
    if (
      !isPlainObject(item) ||
      Object.keys(item).length !== expectedKeys.size ||
      Object.keys(item).some((key) => !expectedKeys.has(key)) ||
      typeof item.step_id !== "string" ||
      !STEP_ID_PATTERN.test(item.step_id) ||
      seenStepIds.has(item.step_id) ||
      item.classification !== "public" ||
      !printableDependencyOutput(item.output) ||
      !HEX_64_PATTERN.test(item.output_fingerprint) ||
      !HEX_64_PATTERN.test(item.provenance_fingerprint) ||
      typeof item.truncated !== "boolean"
    ) {
      return -1;
    }
    const outputBytes = utf8Length(item.output);
    if (outputBytes < 0) return -1;
    totalOutputBytes += outputBytes;
    if (totalOutputBytes > MAX_DEPENDENCY_CONTEXT_BYTES) return -1;
    seenStepIds.add(item.step_id);
  }
  return value.length;
}

export function parseCloudPromptPreview(rawPrompt) {
  if (
    typeof rawPrompt !== "string" ||
    !rawPrompt ||
    rawPrompt.length > MAX_PROMPT_LENGTH
  ) {
    return null;
  }
  const taskMarkerIndex = hasExactlyOneMarker(rawPrompt, TASK_MARKER);
  const rulesMarkerIndex = hasExactlyOneMarker(rawPrompt, RESPONSE_RULES_MARKER);
  if (
    taskMarkerIndex < 0 ||
    rulesMarkerIndex < taskMarkerIndex + TASK_MARKER.length
  ) {
    return null;
  }
  const rawTask = rawPrompt.slice(
    taskMarkerIndex + TASK_MARKER.length,
    rulesMarkerIndex,
  );
  if (!rawTask || rawTask.length > MAX_TASK_LENGTH) return null;

  let task;
  try {
    task = JSON.parse(rawTask);
  } catch (_) {
    return null;
  }
  if (!isPlainObject(task) || rawTask !== JSON.stringify(task)) return null;

  const allowedKeys = new Set([
    "classification",
    "capability",
    "requested_action",
    "objective",
    "constraints",
    "reference_date",
    "dependency_results",
  ]);
  const requiredKeys = new Set([
    "classification",
    "capability",
    "requested_action",
    "objective",
    "constraints",
  ]);
  const keys = Object.keys(task);
  if (
    keys.some((key) => !allowedKeys.has(key)) ||
    [...requiredKeys].some((key) => !Object.hasOwn(task, key))
  ) {
    return null;
  }

  const capability = CAPABILITIES.get(task.capability);
  const dependencyCount = dependencyResultCount(task.dependency_results);
  if (
    task.classification !== "public" ||
    !capability ||
    task.requested_action !== capability.action ||
    typeof task.objective !== "string" ||
    !task.objective.trim() ||
    task.objective.length > MAX_OBJECTIVE_LENGTH ||
    !Array.isArray(task.constraints) ||
    task.constraints.length > MAX_CONSTRAINTS ||
    task.constraints.some(
      (item) =>
        typeof item !== "string" ||
        !item.trim() ||
        item.length > MAX_CONSTRAINT_LENGTH,
    ) ||
    !validReferenceDate(task.reference_date) ||
    dependencyCount < 0
  ) {
    return null;
  }

  return Object.freeze({
    capability: task.capability,
    capabilityLabel: capability.label,
    objective: task.objective.trim(),
    constraints: Object.freeze(task.constraints.map((item) => item.trim())),
    referenceDate: task.reference_date,
    dependencyCount,
  });
}
