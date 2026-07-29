import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/navigation.js", import.meta.url),
  "utf8",
);
const navigation = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class FakeClassList {
  constructor(initial = []) {
    this.values = new Set(initial);
  }

  add(value) {
    this.values.add(value);
  }

  remove(value) {
    this.values.delete(value);
  }

  contains(value) {
    return this.values.has(value);
  }
}

class FakeElement {
  constructor(tagName, ownerDocument, options = {}) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.id = options.id || "";
    this.dataset = { ...(options.dataset || {}) };
    this.classList = new FakeClassList(options.classes || []);
    this.attributes = new Map();
    this.children = [];
    this.parentElement = null;
    this.hidden = false;
    this.tabIndex = 0;
    this.listeners = new Map();
  }

  append(...children) {
    for (const child of children) {
      child.parentElement = this;
      this.children.push(child);
    }
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  hasAttribute(name) {
    return this.attributes.has(name);
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) || new Set();
    callbacks.add(callback);
    this.listeners.set(type, callbacks);
  }

  removeEventListener(type, callback) {
    this.listeners.get(type)?.delete(callback);
  }

  dispatch(type, event = {}) {
    const dispatched = {
      currentTarget: this,
      defaultPrevented: false,
      preventDefault() {
        this.defaultPrevented = true;
      },
      ...event,
    };
    for (const callback of this.listeners.get(type) || []) {
      callback(dispatched);
    }
    return dispatched;
  }

  focus() {
    this.ownerDocument.activeElement = this;
  }

  contains(candidate) {
    if (candidate === this) return true;
    return this.children.some((child) => child.contains(candidate));
  }

  closest(selector) {
    let current = this;
    while (current) {
      if (
        selector === "details" &&
        current.tagName === "DETAILS"
      ) {
        return current;
      }
      if (
        selector === "details[open]" &&
        current.tagName === "DETAILS" &&
        current.open === true
      ) {
        return current;
      }
      current = current.parentElement;
    }
    return null;
  }

  descendants() {
    return this.children.flatMap((child) => [
      child,
      ...child.descendants(),
    ]);
  }

  querySelectorAll(selector) {
    return this.descendants().filter((node) => matches(node, selector));
  }
}

function matches(node, selector) {
  if (selector === "button[data-panel]") {
    return node.tagName === "BUTTON" && typeof node.dataset.panel === "string";
  }
  if (selector === ".panel") return node.classList.contains("panel");
  if (selector === "[data-navigation-more-menu]") {
    return Object.hasOwn(node.dataset, "navigationMoreMenu");
  }
  if (selector === "[data-dashboard-navigation]") {
    return Object.hasOwn(node.dataset, "dashboardNavigation");
  }
  if (selector === "nav") return node.tagName === "NAV";
  return false;
}

class FakeDocument {
  constructor() {
    this.roots = [];
    this.activeElement = null;
  }

  append(...nodes) {
    this.roots.push(...nodes);
  }

  allNodes() {
    return this.roots.flatMap((node) => [node, ...node.descendants()]);
  }

  querySelector(selector) {
    return this.allNodes().find((node) => matches(node, selector)) || null;
  }

  querySelectorAll(selector) {
    return this.allNodes().filter((node) => matches(node, selector));
  }
}

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) || new Set();
    callbacks.add(callback);
    this.listeners.set(type, callbacks);
  }

  removeEventListener(type, callback) {
    this.listeners.get(type)?.delete(callback);
  }

  dispatch(type) {
    for (const callback of this.listeners.get(type) || []) callback();
  }
}

function navigationFixture(names, { hash = "", moreNames = [] } = {}) {
  const documentRef = new FakeDocument();
  const root = new FakeElement("nav", documentRef, {
    dataset: { dashboardNavigation: "" },
  });
  const moreMenu = new FakeElement("div", documentRef, {
    dataset: { navigationMoreMenu: "" },
  });
  const moreDisclosure = new FakeElement("details", documentRef);
  moreDisclosure.open = false;
  moreDisclosure.append(moreMenu);
  const primaryNames = names.filter((name) => !moreNames.includes(name));
  const buttons = new Map();
  const panels = new Map();

  primaryNames.forEach((name, index) => {
    const button = new FakeElement("button", documentRef, {
      classes: index === 0 ? ["active"] : [],
      dataset: { panel: name },
    });
    buttons.set(name, button);
    root.append(button);
  });
  for (const name of moreNames) {
    const button = new FakeElement("button", documentRef, {
      dataset: { panel: name },
    });
    buttons.set(name, button);
    moreMenu.append(button);
  }
  names.forEach((name, index) => {
    const panel = new FakeElement("section", documentRef, {
      classes: index === 0 ? ["panel", "active"] : ["panel"],
      id: name,
    });
    panels.set(name, panel);
  });
  documentRef.append(root, moreDisclosure, ...panels.values());

  const locationRef = { hash };
  const historyCalls = [];
  const historyRef = {
    pushState(_state, _title, nextHash) {
      historyCalls.push(["push", nextHash]);
      locationRef.hash = nextHash;
    },
    replaceState(_state, _title, nextHash) {
      historyCalls.push(["replace", nextHash]);
      locationRef.hash = nextHash;
    },
  };
  const eventTargetRef = new FakeEventTarget();
  const controller = navigation.createNavigationController({
    documentRef,
    eventTargetRef,
    historyRef,
    locationRef,
  });
  return {
    buttons,
    controller,
    documentRef,
    eventTargetRef,
    historyCalls,
    locationRef,
    moreDisclosure,
    moreMenu,
    panels,
    root,
  };
}

test("initializes tab and tabpanel ARIA with one visible panel", () => {
  const fixture = navigationFixture(["chat", "todos", "pomodoro"]);

  fixture.controller.initialize();

  assert.equal(fixture.root.getAttribute("role"), "tablist");
  assert.equal(
    fixture.root.getAttribute("aria-label"),
    "Điều hướng dashboard",
  );
  assert.deepEqual(
    [...fixture.buttons.values()].map((button) => [
      button.getAttribute("role"),
      button.getAttribute("aria-selected"),
      button.tabIndex,
    ]),
    [
      ["tab", "true", 0],
      ["tab", "false", -1],
      ["tab", "false", -1],
    ],
  );
  assert.deepEqual(
    [...fixture.panels.values()].map((panel) => [
      panel.getAttribute("role"),
      panel.hidden,
    ]),
    [
      ["tabpanel", false],
      ["tabpanel", true],
      ["tabpanel", true],
    ],
  );
  assert.equal(fixture.controller.getCurrent(), "chat");
  assert.deepEqual(fixture.historyCalls, [["replace", "#chat"]]);
});

test("uses a valid URL hash as the initial panel", () => {
  const fixture = navigationFixture(["chat", "todos"], { hash: "#todos" });

  fixture.controller.initialize();

  assert.equal(fixture.controller.getCurrent(), "todos");
  assert.equal(fixture.panels.get("chat").hidden, true);
  assert.equal(fixture.panels.get("todos").hidden, false);
  assert.deepEqual(fixture.historyCalls, []);
});

test("supports panel buttons in an external More menu", () => {
  const fixture = navigationFixture(["chat", "todos", "memories"], {
    moreNames: ["memories"],
  });
  fixture.controller.initialize();

  fixture.buttons.get("memories").dispatch("click");

  assert.equal(fixture.controller.getCurrent(), "memories");
  assert.equal(fixture.panels.get("memories").hidden, false);
  assert.equal(
    fixture.root.getAttribute("aria-owns"),
    fixture.buttons.get("memories").id,
  );
  assert.deepEqual(fixture.historyCalls.at(-1), ["push", "#memories"]);
});

test("show and getCurrent expose a deterministic controller API", () => {
  const fixture = navigationFixture(["chat", "calendar"]);
  fixture.controller.initialize();

  assert.equal(
    fixture.controller.show("calendar", { updateUrl: false }),
    true,
  );
  assert.equal(fixture.controller.getCurrent(), "calendar");
  assert.equal(fixture.controller.show("missing"), false);
  assert.equal(fixture.controller.getCurrent(), "calendar");
});

test("ArrowLeft and ArrowRight wrap and move focus", () => {
  const fixture = navigationFixture(["chat", "todos", "notes"]);
  fixture.controller.initialize();

  const left = fixture.buttons
    .get("chat")
    .dispatch("keydown", { key: "ArrowLeft" });
  assert.equal(left.defaultPrevented, true);
  assert.equal(fixture.controller.getCurrent(), "notes");
  assert.equal(fixture.documentRef.activeElement, fixture.buttons.get("notes"));

  fixture.buttons.get("notes").dispatch("keydown", { key: "ArrowRight" });
  assert.equal(fixture.controller.getCurrent(), "chat");
  assert.equal(fixture.documentRef.activeElement, fixture.buttons.get("chat"));
});

test("keyboard navigation opens the More disclosure before focusing its tab", () => {
  const fixture = navigationFixture(["chat", "todos", "memories"], {
    moreNames: ["memories"],
  });
  fixture.controller.initialize();

  fixture.buttons
    .get("todos")
    .dispatch("keydown", { key: "ArrowRight" });

  assert.equal(fixture.controller.getCurrent(), "memories");
  assert.equal(fixture.moreDisclosure.open, true);
  assert.equal(
    fixture.documentRef.activeElement,
    fixture.buttons.get("memories"),
  );
});

test("Home and End activate the first and last tabs", () => {
  const fixture = navigationFixture(["chat", "todos", "notes"]);
  fixture.controller.initialize();

  fixture.buttons.get("chat").dispatch("keydown", { key: "End" });
  assert.equal(fixture.controller.getCurrent(), "notes");

  fixture.buttons.get("notes").dispatch("keydown", { key: "Home" });
  assert.equal(fixture.controller.getCurrent(), "chat");
});

test("hashchange restores a known panel without adding history", () => {
  const fixture = navigationFixture(["chat", "todos"]);
  fixture.controller.initialize();
  const historyCount = fixture.historyCalls.length;

  fixture.locationRef.hash = "#todos";
  fixture.eventTargetRef.dispatch("hashchange");

  assert.equal(fixture.controller.getCurrent(), "todos");
  assert.equal(fixture.historyCalls.length, historyCount);
});

test("module-level show and get-current API delegates to the controller", () => {
  const fixture = navigationFixture(["chat", "profile"]);
  navigation.initializeNavigation({
    documentRef: fixture.documentRef,
    eventTargetRef: fixture.eventTargetRef,
    historyRef: fixture.historyCalls.length
      ? undefined
      : {
          pushState(_state, _title, nextHash) {
            fixture.locationRef.hash = nextHash;
          },
          replaceState(_state, _title, nextHash) {
            fixture.locationRef.hash = nextHash;
          },
        },
    locationRef: fixture.locationRef,
  });

  assert.equal(navigation.showPanel("profile", { updateUrl: false }), true);
  assert.equal(navigation.getCurrentPanel(), "profile");
  navigation.destroyNavigation();
  assert.equal(navigation.getCurrentPanel(), null);
});
