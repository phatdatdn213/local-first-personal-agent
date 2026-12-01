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
    onDecision() {},
  });
  return { controller, elements, sourceTab };
}

test("opens the drawer and updates its badge from the safe presentation", () => {
  const { controller, elements } = fixture();

  const count = controller.render([
    {
      id: "action-7",
      allow_always: false,
      presentation: {
        title: "Đánh dấu việc là đã hoàn thành",
        description: "Chuyển việc đã chọn sang danh sách hoàn thành.",
        impact: "Dữ liệu lưu trên máy này sẽ được thay đổi.",
        fields: [{ label: "Việc cần làm", value: "Số 7" }],
        can_approve: true,
      },
    },
  ]);

  assert.equal(count, 1);
  assert.equal(controller.getPendingCount(), 1);
  assert.deepEqual(controller.getPendingIds(), ["action-7"]);
  assert.equal(elements.drawer.hidden, false);
  assert.equal(elements.heading.focused, true);
  assert.equal(elements.countBadge.textContent, "1");
  assert.equal(elements.countBadge.hidden, false);
  assert.match(elements.container.innerHTML, /Đánh dấu việc là đã hoàn thành/);
  assert.match(elements.container.innerHTML, /<dd>Số 7<\/dd>/);
  assert.doesNotMatch(elements.container.innerHTML, /complete_todo|todo_id/);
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
  assert.deepEqual(controller.getPendingIds(), []);

  assert.equal(elements.drawer.hidden, true);
  assert.equal(elements.countBadge.hidden, true);
  assert.equal(elements.trigger.attributes.get("aria-expanded"), "false");
  assert.match(elements.container.innerHTML, /Không có hành động nào/);
  elements.trigger.dispatch("click");
  controller.render([], { preserveEmpty: true });
  assert.equal(elements.drawer.hidden, false);
});
