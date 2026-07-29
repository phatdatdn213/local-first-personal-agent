import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const viewSource = await readFile(
  new URL("../../src/interfaces/static/js/approval-view.js", import.meta.url),
  "utf8",
);
const viewUrl = dataModule(viewSource);
const controllerSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/approval-controller.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./approval-view.js"', JSON.stringify(viewUrl));
const approval = await import(dataModule(controllerSource));

class FakeClassList {
  constructor() {
    this.values = new Set();
  }

  toggle(name, enabled) {
    if (enabled) this.values.add(name);
    else this.values.delete(name);
  }

  contains(name) {
    return this.values.has(name);
  }
}

class FakeElement {
  constructor() {
    this.attributes = new Map();
    this.classList = new FakeClassList();
    this.hidden = false;
    this.innerHTML = "";
    this.listeners = new Map();
    this.textContent = "";
    this.focused = false;
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }

  contains(node) {
    return node?.inside === true;
  }

  dispatch(type, event = {}) {
    this.listeners.get(type)?.(event);
  }

  focus() {
    this.focused = true;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

function fixture() {
  const elements = {
    closeButton: new FakeElement(),
    container: new FakeElement(),
    countBadge: new FakeElement(),
    drawer: new FakeElement(),
    heading: new FakeElement(),
    status: new FakeElement(),
    trigger: new FakeElement(),
  };
  elements.drawer.hidden = true;
  const sourceTab = new FakeElement();
  const controller = approval.createApprovalController({
    ...elements,
    documentRef: {
      querySelector(selector) {
        return selector === '[data-panel="todos"]' ? sourceTab : null;
      },
    },
    lookupTodo(id) {
      return id === 7 ? { id: 7, title: "Báo cáo" } : undefined;
    },
    onDecision() {},
  });
  return { controller, elements, sourceTab };
}

test("opens the drawer, updates its badge, and enriches local Todo context", () => {
  const { controller, elements } = fixture();

  const count = controller.render([
    {
      id: "action-7",
      tool: "complete_todo",
      arguments: { todo_id: 7 },
    },
  ]);

  assert.equal(count, 1);
  assert.equal(controller.getPendingCount(), 1);
  assert.equal(elements.drawer.hidden, false);
  assert.equal(elements.heading.focused, true);
  assert.equal(elements.countBadge.textContent, "1");
  assert.equal(elements.countBadge.hidden, false);
  assert.match(elements.container.innerHTML, /Việc cần làm số 7 — Báo cáo/);
});

test("closing restores focus to the source control or its navigation tab", () => {
  const { controller, elements, sourceTab } = fixture();
  const sourceControl = new FakeElement();

  controller.captureSource("todos", sourceControl);
  controller.open();
  elements.closeButton.dispatch("click");
  assert.equal(elements.drawer.hidden, true);
  assert.equal(sourceControl.focused, true);

  sourceControl.focused = false;
  sourceControl.isConnected = false;
  controller.open();
  elements.drawer.dispatch("keydown", { key: "Escape" });
  assert.equal(sourceTab.focused, true);
});

test("empty rendering closes the drawer while keeping the trigger usable", () => {
  const { controller, elements } = fixture();
  controller.render([]);

  assert.equal(elements.drawer.hidden, true);
  assert.equal(elements.countBadge.hidden, true);
  assert.equal(elements.trigger.attributes.get("aria-expanded"), "false");
  assert.match(elements.container.innerHTML, /Không có hành động nào/);
});
