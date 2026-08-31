import {
  COMMON_RESEARCH_FIELDS,
  getResearchIntent,
  listResearchIntents,
} from "./research-intent-registry.js";

const ADVANCED_FIELD_IDS = new Set([
  "language",
  "sourcePriority",
  "extraNote",
]);
const COMMON_CONTROL_IDS = Object.freeze({
  extraNote: "researchExtraNote",
  intent: "researchIntent",
  knowledgeLevel: "researchKnowledgeLevel",
  language: "researchLanguage",
  outputFormat: "researchOutputFormat",
  sourcePriority: "researchSourcePriority",
  topic: "researchTopic",
});
const FIELD_ID_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/;

function byId(documentRef, id) {
  const node = documentRef.getElementById(id);
  if (!node) throw new Error(`Missing research form element: ${id}`);
  return node;
}

function safeField(field) {
  if (!field || typeof field !== "object") return null;
  const id = String(field.id || "");
  const label = String(field.label || "").trim();
  const type = String(field.type || "");
  if (!FIELD_ID_PATTERN.test(id) || !label) return null;
  if (!new Set(["checkbox", "select", "text", "textarea"]).has(type)) {
    return null;
  }
  return { ...field, id, label, type };
}

function normalizedOption(option) {
  if (typeof option === "string") {
    return { label: option, value: option };
  }
  if (!option || typeof option !== "object") return null;
  const value = String(option.value ?? option.id ?? "");
  const label = String(option.label ?? option.value ?? option.id ?? "").trim();
  return value && label ? { label, value } : null;
}

function intentOptions() {
  return listResearchIntents()
    .map((intent) => normalizedOption({
      label: intent?.label,
      value: intent?.id,
    }))
    .filter(Boolean);
}

function fieldOptions(field) {
  if (field.id === "intent") return intentOptions();
  return (Array.isArray(field.options) ? field.options : [])
    .map(normalizedOption)
    .filter(Boolean);
}

function appendHelp(documentRef, wrapper, control, field, controlId) {
  const description = String(field.description || field.help || "").trim();
  if (!description) return;
  const help = documentRef.createElement("span");
  help.className = "meta";
  help.id = `${controlId}Help`;
  help.textContent = description;
  control.setAttribute("aria-describedby", help.id);
  wrapper.appendChild(help);
}

function controlForField(documentRef, rawField, { scope = "common" } = {}) {
  const field = safeField(rawField);
  if (!field) return null;
  const wrapper = documentRef.createElement("div");
  wrapper.className = "research-form-field";
  wrapper.dataset.fieldId = field.id;
  wrapper.dataset.fieldScope = scope;
  if (
    field.id === "topic" ||
    field.id === "extraNote" ||
    field.wide === true
  ) {
    wrapper.dataset.wide = "true";
  }

  const controlId = scope === "common"
    ? COMMON_CONTROL_IDS[field.id] || `research-${field.id}`
    : `researchIntentField-${field.id}`;
  const label = documentRef.createElement("label");
  label.htmlFor = controlId;
  label.textContent = field.label;
  if (field.required === true) {
    const marker = documentRef.createElement("span");
    marker.className = "research-required-marker";
    marker.setAttribute("aria-hidden", "true");
    marker.textContent = " *";
    label.appendChild(marker);
  }
  let control;
  if (field.type === "select") {
    control = documentRef.createElement("select");
    const placeholder = documentRef.createElement("option");
    placeholder.value = "";
    placeholder.textContent = field.required === true
      ? "Chọn một lựa chọn"
      : "Không yêu cầu";
    control.appendChild(placeholder);
    for (const option of fieldOptions(field)) {
      const node = documentRef.createElement("option");
      node.value = option.value;
      node.textContent = option.label;
      control.appendChild(node);
    }
  } else if (field.type === "textarea") {
    control = documentRef.createElement("textarea");
    control.rows = field.id === "topic" ? 3 : 2;
  } else {
    control = documentRef.createElement("input");
    control.type = field.type;
  }

  control.id = controlId;
  control.dataset.researchFieldId = field.id;
  control.dataset.researchFieldScope = scope;
  control.dataset.researchFieldType = field.type;
  if (field.type === "text" || field.type === "textarea") {
    control.dataset.speechInput = "true";
  }
  control.required = field.required === true;
  if (Number.isSafeInteger(field.maxLength) && field.maxLength > 0) {
    control.maxLength = field.maxLength;
  }
  if (field.placeholder) control.placeholder = String(field.placeholder);
  if (field.type === "checkbox") {
    control.checked = field.defaultValue === true;
    control.dataset.defaultChecked = String(control.checked);
    wrapper.className += " research-checkbox-field";
  } else {
    const defaultValue = String(field.defaultValue ?? "");
    control.value = defaultValue;
    control.dataset.defaultValue = defaultValue;
  }
  if (field.type === "checkbox") {
    wrapper.appendChild(control);
    wrapper.appendChild(label);
  } else {
    wrapper.appendChild(label);
    wrapper.appendChild(control);
  }
  appendHelp(documentRef, wrapper, control, field, controlId);
  return wrapper;
}

function appendFields(documentRef, container, fields, scope) {
  container.replaceChildren();
  const seen = new Set();
  for (const rawField of Array.isArray(fields) ? fields : []) {
    const field = safeField(rawField);
    if (!field || seen.has(field.id)) continue;
    seen.add(field.id);
    const wrapper = controlForField(documentRef, field, { scope });
    if (wrapper) container.appendChild(wrapper);
  }
}

function inputNodes(container) {
  return Array.from(container.querySelectorAll("[data-research-field-id]"));
}

function controlValue(control) {
  if (control?.dataset?.researchFieldType === "checkbox") {
    return control.checked === true;
  }
  return String(control?.value ?? "").trim();
}

export function readResearchDynamicForm(documentRef = document) {
  const values = { intentFields: {} };
  for (const containerId of [
    "researchCommonFields",
    "researchAdvancedFieldList",
    "researchIntentFields",
  ]) {
    for (const control of inputNodes(byId(documentRef, containerId))) {
      const fieldId = String(control.dataset.researchFieldId || "");
      if (!FIELD_ID_PATTERN.test(fieldId)) continue;
      if (control.dataset.researchFieldScope === "intent") {
        values.intentFields[fieldId] = controlValue(control);
      } else {
        values[fieldId] = controlValue(control);
      }
    }
  }
  return values;
}

export function setResearchDynamicFormStatus(
  message,
  kind = "info",
  documentRef = document,
) {
  const status = byId(documentRef, "researchDynamicFieldsStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function initializeResearchDynamicForm({
  documentRef = document,
  initialValues = {},
  onChanged,
} = {}) {
  const commonContainer = byId(documentRef, "researchCommonFields");
  const advancedContainer = byId(documentRef, "researchAdvancedFieldList");
  const intentContainer = byId(documentRef, "researchIntentFields");
  const intentDescription = byId(documentRef, "researchIntentDescription");
  const intentSection = intentContainer.parentElement;
  let formDisabled = false;
  const commonFields = Array.isArray(COMMON_RESEARCH_FIELDS)
    ? COMMON_RESEARCH_FIELDS
    : [];
  appendFields(
    documentRef,
    commonContainer,
    commonFields.filter((field) => !ADVANCED_FIELD_IDS.has(field?.id)),
    "common",
  );
  appendFields(
    documentRef,
    advancedContainer,
    commonFields.filter((field) => ADVANCED_FIELD_IDS.has(field?.id)),
    "common",
  );

  const intentControl = byId(documentRef, COMMON_CONTROL_IDS.intent);

  function renderIntentFields(intentId, intentValues = {}) {
    const intent = getResearchIntent(intentId);
    if (!intent) {
      intentContainer.replaceChildren();
      intentDescription.textContent =
        "Chọn mục đích nghiên cứu để xem các câu hỏi phù hợp.";
      if (intentSection) intentSection.hidden = true;
      return;
    }
    intentDescription.textContent = String(intent.description || "");
    appendFields(documentRef, intentContainer, intent.fields, "intent");
    if (intentSection) intentSection.hidden = false;
    for (const control of inputNodes(intentContainer)) {
      const fieldId = control.dataset.researchFieldId;
      control.disabled = formDisabled;
      if (Object.hasOwn(intentValues, fieldId)) {
        if (control.dataset.researchFieldType === "checkbox") {
          control.checked = intentValues[fieldId] === true;
        } else {
          control.value = String(intentValues[fieldId] ?? "");
        }
      }
    }
  }

  function notifyChanged() {
    if (typeof onChanged === "function") {
      onChanged(readResearchDynamicForm(documentRef));
    }
  }

  function setValues(values = {}) {
    for (const container of [commonContainer, advancedContainer]) {
      for (const control of inputNodes(container)) {
        const fieldId = control.dataset.researchFieldId;
        if (Object.hasOwn(values, fieldId)) {
          if (control.dataset.researchFieldType === "checkbox") {
            control.checked = values[fieldId] === true;
          } else {
            control.value = String(values[fieldId] ?? "");
          }
        }
      }
    }
    renderIntentFields(intentControl.value, values.intentFields || {});
  }

  function setDisabled(value) {
    formDisabled = value === true;
    for (const container of [commonContainer, advancedContainer, intentContainer]) {
      for (const control of inputNodes(container)) {
        control.disabled = formDisabled;
      }
    }
  }

  function reset() {
    for (const container of [commonContainer, advancedContainer]) {
      for (const control of inputNodes(container)) {
        if (control.dataset.researchFieldType === "checkbox") {
          control.checked = control.dataset.defaultChecked === "true";
        } else {
          control.value = control.dataset.defaultValue || "";
        }
      }
    }
    intentControl.value = intentControl.dataset.defaultValue || "";
    renderIntentFields(intentControl.value);
    byId(documentRef, "researchAdvancedFields").open = false;
    setResearchDynamicFormStatus("", "info", documentRef);
  }

  intentControl.addEventListener("change", () => {
    renderIntentFields(intentControl.value);
    const intent = getResearchIntent(intentControl.value);
    setResearchDynamicFormStatus(
      intent ? `Đã chọn: ${intent.label}.` : "Hãy chọn mục đích nghiên cứu.",
      "info",
      documentRef,
    );
    notifyChanged();
  });
  for (const container of [commonContainer, advancedContainer, intentContainer]) {
    container.addEventListener("input", notifyChanged);
    container.addEventListener("change", notifyChanged);
  }

  setValues(initialValues);
  return Object.freeze({
    focus() {
      byId(documentRef, COMMON_CONTROL_IDS.topic).focus();
    },
    focusField(fieldId) {
      if (ADVANCED_FIELD_IDS.has(fieldId)) {
        byId(documentRef, "researchAdvancedFields").open = true;
      }
      const controlId = COMMON_CONTROL_IDS[fieldId] ||
        `researchIntentField-${fieldId}`;
      const control = documentRef.getElementById(controlId);
      if (!control || typeof control.focus !== "function") return false;
      control.focus();
      return true;
    },
    reset,
    setDisabled,
    setValues,
    values() {
      return readResearchDynamicForm(documentRef);
    },
  });
}
