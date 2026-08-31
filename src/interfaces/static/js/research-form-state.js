import {
  COMMON_RESEARCH_FIELDS,
  getResearchIntent,
} from "./research-intent-registry.js";

const COMMON_FIELD_IDS = new Set(COMMON_RESEARCH_FIELDS.map(({ id }) => id));
const STATE_KEYS = new Set([
  ...COMMON_FIELD_IDS,
  "intentFields",
]);

function frozen(value) {
  if (!value || typeof value !== "object" || Object.isFrozen(value)) {
    return value;
  }
  for (const item of Object.values(value)) frozen(item);
  return Object.freeze(value);
}

function plainObject(value) {
  return Boolean(
    value &&
      typeof value === "object" &&
      !Array.isArray(value) &&
      (Object.getPrototypeOf(value) === Object.prototype ||
        Object.getPrototypeOf(value) === null),
  );
}

function assertKnownKeys(value, allowed, label) {
  for (const key of Object.keys(value)) {
    if (!allowed.has(key)) throw new TypeError(`${label} contains an unknown field: ${key}`);
  }
}

function emptyValue(field) {
  if (Object.hasOwn(field, "defaultValue")) return field.defaultValue;
  return field.kind === "checkbox" ? false : "";
}

function validateValueShape(field, value, { allowEmpty = true } = {}) {
  if (field.kind === "checkbox") {
    if (typeof value !== "boolean") {
      throw new TypeError(`${field.id} must be a boolean.`);
    }
    return value;
  }
  if (typeof value !== "string") {
    throw new TypeError(`${field.id} must be a string.`);
  }
  if (!value && allowEmpty) return value;
  if (field.maxLength !== undefined && value.length > field.maxLength) {
    throw new RangeError(`${field.id} exceeds its maximum length.`);
  }
  if (
    field.kind === "select" &&
    value &&
    !field.options.some((item) => item.value === value)
  ) {
    throw new RangeError(`${field.id} contains an unsupported option.`);
  }
  return value;
}

function commonField(id) {
  return COMMON_RESEARCH_FIELDS.find((field) => field.id === id) || null;
}

function dynamicDefaults(intent) {
  return Object.fromEntries(
    intent.fields.map((field) => [field.id, emptyValue(field)]),
  );
}

function normalizeInitial(initial) {
  if (!plainObject(initial)) {
    throw new TypeError("Research form state must be a plain object.");
  }
  assertKnownKeys(initial, STATE_KEYS, "Research form state");
  const state = Object.fromEntries(
    COMMON_RESEARCH_FIELDS.map((field) => [
      field.id,
      validateValueShape(
        field,
        Object.hasOwn(initial, field.id) ? initial[field.id] : emptyValue(field),
      ),
    ]),
  );
  const intent = state.intent ? getResearchIntent(state.intent) : null;
  if (state.intent && intent === null) {
    throw new RangeError("Research intent is unsupported.");
  }
  const suppliedFields = initial.intentFields ?? {};
  if (!plainObject(suppliedFields)) {
    throw new TypeError("Intent fields must be a plain object.");
  }
  if (intent === null) {
    if (Object.keys(suppliedFields).length) {
      throw new RangeError("Intent fields require a supported research intent.");
    }
    state.intentFields = {};
    return frozen(state);
  }
  const byId = new Map(intent.fields.map((field) => [field.id, field]));
  assertKnownKeys(suppliedFields, new Set(byId.keys()), "Intent fields");
  state.intentFields = dynamicDefaults(intent);
  for (const [id, value] of Object.entries(suppliedFields)) {
    state.intentFields[id] = validateValueShape(byId.get(id), value);
  }
  return frozen(state);
}

function assertState(state) {
  return normalizeInitial(state);
}

export function createResearchFormState(initial = {}) {
  return normalizeInitial(initial);
}

export function researchFieldsForState(state) {
  const current = assertState(state);
  return getResearchIntent(current.intent)?.fields || Object.freeze([]);
}

export function researchFormValue(state, fieldId) {
  const current = assertState(state);
  if (COMMON_FIELD_IDS.has(fieldId)) return current[fieldId];
  if (Object.hasOwn(current.intentFields, fieldId)) {
    return current.intentFields[fieldId];
  }
  throw new RangeError(`Unknown research field: ${fieldId}`);
}

export function updateResearchFormState(state, fieldId, value) {
  const current = assertState(state);
  if (typeof fieldId !== "string" || !fieldId) {
    throw new TypeError("Research field ID is required.");
  }
  if (COMMON_FIELD_IDS.has(fieldId)) {
    const descriptor = commonField(fieldId);
    const nextValue = validateValueShape(descriptor, value);
    const next = {
      ...current,
      intentFields: { ...current.intentFields },
      [fieldId]: nextValue,
    };
    if (fieldId === "intent" && nextValue !== current.intent) {
      const intent = nextValue ? getResearchIntent(nextValue) : null;
      next.intentFields = intent ? dynamicDefaults(intent) : {};
    }
    return frozen(next);
  }
  const descriptor = getResearchIntent(current.intent)?.fields.find(
    (field) => field.id === fieldId,
  );
  if (!descriptor) throw new RangeError(`Unknown research field: ${fieldId}`);
  return frozen({
    ...current,
    intentFields: {
      ...current.intentFields,
      [fieldId]: validateValueShape(descriptor, value),
    },
  });
}

function fieldError(field, value) {
  if (field.required) {
    if (field.kind === "checkbox" && value !== true) {
      return `${field.label} cần được xác nhận.`;
    }
    if (field.kind !== "checkbox" && !value.trim()) {
      return `${field.label} là thông tin bắt buộc.`;
    }
  }
  return "";
}

export function validateResearchFormState(state) {
  const current = assertState(state);
  const errors = [];
  for (const field of COMMON_RESEARCH_FIELDS) {
    const message = fieldError(field, current[field.id]);
    if (message) errors.push(frozen({ field: field.id, message }));
  }
  const intent = getResearchIntent(current.intent);
  if (intent) {
    for (const field of intent.fields) {
      const message = fieldError(field, current.intentFields[field.id]);
      if (message) errors.push(frozen({ field: field.id, message }));
    }
  }
  return frozen({ valid: errors.length === 0, errors });
}
