const ACTIVE_EXECUTION_KEY = "tro-li-cloud-execution-id-v2";
const EXECUTION_ID_PATTERN = /^[0-9a-f]{32}$/;
const SESSION_SCHEMA_VERSION = "specialist_workspace_session.v1";
const EXECUTION_CHANNELS = Object.freeze(["local", "manual", "cloud"]);

function storageRef() {
  try {
    return globalThis.sessionStorage || null;
  } catch (_) {
    return null;
  }
}

function storedExecutionValue() {
  try {
    return storageRef()?.getItem(ACTIVE_EXECUTION_KEY) || "";
  } catch (_) {
    return "";
  }
}

export function activeSpecialistExecution() {
  const stored = storedExecutionValue();
  if (EXECUTION_ID_PATTERN.test(stored)) {
    return Object.freeze({ executionId: stored, expectedChannel: null });
  }
  try {
    const value = JSON.parse(stored);
    if (
      value?.schema_version !== SESSION_SCHEMA_VERSION ||
      !EXECUTION_ID_PATTERN.test(value?.execution_id) ||
      !EXECUTION_CHANNELS.includes(value?.expected_channel)
    ) {
      return null;
    }
    return Object.freeze({
      executionId: value.execution_id,
      expectedChannel: value.expected_channel,
    });
  } catch (_) {
    return null;
  }
}

export function activeCloudExecutionId() {
  return activeSpecialistExecution()?.executionId || "";
}

export function rememberCloudExecutionId(value) {
  const normalized = String(value || "");
  if (!EXECUTION_ID_PATTERN.test(normalized)) {
    throw new Error("Cloud execution ID is invalid.");
  }
  try {
    storageRef()?.setItem(ACTIVE_EXECUTION_KEY, normalized);
  } catch (_) {
    // The active page remains usable when session storage is unavailable.
  }
  return normalized;
}

export function rememberSpecialistExecution(executionId, expectedChannel) {
  const normalizedId = String(executionId || "");
  const normalizedChannel = String(expectedChannel || "");
  if (!EXECUTION_ID_PATTERN.test(normalizedId)) {
    throw new Error("Specialist execution ID is invalid.");
  }
  if (!EXECUTION_CHANNELS.includes(normalizedChannel)) {
    throw new Error("Specialist execution channel is invalid.");
  }
  try {
    storageRef()?.setItem(
      ACTIVE_EXECUTION_KEY,
      JSON.stringify({
        schema_version: SESSION_SCHEMA_VERSION,
        execution_id: normalizedId,
        expected_channel: normalizedChannel,
      }),
    );
  } catch (_) {
    // The active page remains usable when session storage is unavailable.
  }
  return Object.freeze({
    executionId: normalizedId,
    expectedChannel: normalizedChannel,
  });
}

export function clearCloudExecutionId() {
  try {
    storageRef()?.removeItem(ACTIVE_EXECUTION_KEY);
  } catch (_) {
    // Nothing else is stored in the browser for this workflow.
  }
}

export function createCloudClientRequestId(cryptoRef = globalThis.crypto) {
  if (typeof cryptoRef?.randomUUID === "function") {
    const value = cryptoRef.randomUUID().replaceAll("-", "").toLowerCase();
    if (EXECUTION_ID_PATTERN.test(value)) return value;
  }
  if (typeof cryptoRef?.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoRef.getRandomValues(bytes);
    return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
  }
  throw new Error("Secure random source is unavailable.");
}

export const cloudExecutionStorageKey = ACTIVE_EXECUTION_KEY;
export const specialistWorkspaceSessionSchemaVersion = SESSION_SCHEMA_VERSION;
