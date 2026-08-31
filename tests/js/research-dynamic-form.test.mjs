import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const registrySource = await readFile(
  new URL(
    "../../src/interfaces/static/js/research-intent-registry.js",
    import.meta.url,
  ),
  "utf8",
);
const formSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/research-dynamic-form.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace(
  '"./research-intent-registry.js"',
  JSON.stringify(dataModule(registrySource)),
);
const form = await import(dataModule(formSource));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.dataset = {};
    this.attributes = new Map();
    this.disabled = false;
    this.focused = false;
    this.hidden = false;
    this.id = "";
    this.listeners = new Map();
    this.open = false;
    this.parentElement = null;
    this.required = false;
    this.textContent = "";
    this.value = "";
  }

  addEventListener(name, listener) {
    const listeners = this.listeners.get(name) || [];
    listeners.push(listener);
    this.listeners.set(name, listeners);
  }

  appendChild(child) {
    child.parentElement = this;
    this.children.push(child);
    return child;
  }

  dispatch(name) {
    const event = { target: this };
    let current = this;
    while (current) {
      for (const listener of current.listeners.get(name) || []) listener(event);
      current = current.parentElement;
    }
  }

  focus() {
    this.focused = true;
  }

  querySelectorAll(selector) {
    if (selector !== "[data-research-field-id]") return [];
    const matches = [];
    for (const child of this.children) {
      if (child.dataset.researchFieldId) matches.push(child);
      matches.push(...child.querySelectorAll(selector));
    }
    return matches;
  }

  replaceChildren(...children) {
    this.children = [];
    for (const child of children) this.appendChild(child);
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

class FakeDocument {
  constructor() {
    this.roots = [];
  }

  add(id, tagName = "div", parent = null) {
    const node = this.createElement(tagName);
    node.id = id;
    if (parent) parent.appendChild(node);
    else this.roots.push(node);
    return node;
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  getElementById(id) {
    function find(node) {
      if (node.id === id) return node;
      for (const child of node.children) {
        const found = find(child);
        if (found) return found;
      }
      return null;
    }
    for (const root of this.roots) {
      const found = find(root);
      if (found) return found;
    }
    return null;
  }
}

function installDocument() {
  const documentRef = new FakeDocument();
  documentRef.add("researchCommonFields");
  documentRef.add("researchAdvancedFieldList");
  const section = documentRef.add("researchIntentSection", "fieldset");
  documentRef.add("researchIntentDescription", "p", section);
  documentRef.add("researchIntentFields", "div", section);
  documentRef.add("researchAdvancedFields", "details");
  documentRef.add("researchDynamicFieldsStatus", "p");
  return documentRef;
}

test("renders common and intent fields from registries with accessible controls", () => {
  const documentRef = installDocument();
  const controller = form.initializeResearchDynamicForm({
    documentRef,
    initialValues: { intent: "understand" },
  });

  assert.ok(documentRef.getElementById("researchTopic"));
  assert.ok(documentRef.getElementById("researchIntent"));
  assert.equal(
    documentRef.getElementById("researchTopic").dataset.speechInput,
    "true",
  );
  assert.equal(
    documentRef.getElementById("researchIntent").dataset.speechInput,
    undefined,
  );
  assert.ok(documentRef.getElementById("researchLanguage"));
  assert.equal(
    documentRef.getElementById("researchLanguage").parentElement.parentElement.id,
    "researchAdvancedFieldList",
  );
  assert.ok(documentRef.getElementById("researchSourcePriority"));
  assert.equal(documentRef.getElementById("researchIntent").value, "understand");
  assert.ok(documentRef.getElementById("researchIntentField-focus"));
  assert.equal(
    documentRef.getElementById("researchIntentField-focus").dataset
      .speechInput,
    "true",
  );
  assert.equal(
    documentRef.getElementById("researchIntentDescription").textContent,
    "Giải thích khái niệm, nguyên lý và ví dụ theo trình độ hiện tại.",
  );
  assert.deepEqual(controller.values().intentFields, {
    focus: "",
    depth: "standard",
    includeExamples: true,
  });
});

test("changing purpose replaces only purpose-specific fields", () => {
  const documentRef = installDocument();
  let changed = null;
  form.initializeResearchDynamicForm({
    documentRef,
    initialValues: { intent: "understand" },
    onChanged: (values) => {
      changed = values;
    },
  });
  const intent = documentRef.getElementById("researchIntent");
  intent.value = "learning_plan";
  intent.dispatch("change");

  assert.equal(documentRef.getElementById("researchIntentField-focus"), null);
  assert.ok(documentRef.getElementById("researchIntentField-targetOutcome"));
  assert.equal(changed.intent, "learning_plan");
  assert.match(
    documentRef.getElementById("researchDynamicFieldsStatus").textContent,
    /Nghiên cứu nền cho lộ trình học/,
  );
});

test("collects nested values and supports lock, reset, and focus", () => {
  const documentRef = installDocument();
  const controller = form.initializeResearchDynamicForm({
    documentRef,
    initialValues: {
      intent: "learning_plan",
      intentFields: {
        duration: "8_weeks",
        targetOutcome: "Tự phân tích một bộ dữ liệu",
        timeCommitment: "30_minutes_daily",
      },
      topic: "Học data analysis",
    },
  });

  assert.equal(controller.values().topic, "Học data analysis");
  assert.deepEqual(controller.values().intentFields, {
    duration: "8_weeks",
    targetOutcome: "Tự phân tích một bộ dữ liệu",
    timeCommitment: "30_minutes_daily",
  });
  controller.setDisabled(true);
  assert.equal(documentRef.getElementById("researchTopic").disabled, true);
  assert.equal(
    documentRef.getElementById("researchIntentField-targetOutcome").disabled,
    true,
  );

  assert.equal(controller.focusField("targetOutcome"), true);
  assert.equal(
    documentRef.getElementById("researchIntentField-targetOutcome").focused,
    true,
  );
  assert.equal(controller.focusField("sourcePriority"), true);
  assert.equal(documentRef.getElementById("researchAdvancedFields").open, true);
  assert.equal(controller.focusField("not-a-field"), false);

  controller.reset();
  assert.equal(controller.values().topic, "");
  assert.equal(controller.values().intent, "");
  assert.equal(controller.values().knowledgeLevel, "");
  controller.focus();
  assert.equal(documentRef.getElementById("researchTopic").focused, true);
});
