import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiSource = await readFile(
  new URL("../../src/interfaces/static/js/ui.js", import.meta.url),
  "utf8",
);
const sourceViewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/knowledge-source-view.js",
    import.meta.url,
  ),
  "utf8",
);
const viewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/research-library-view.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./ui.js"', JSON.stringify(dataModule(uiSource)))
  .replace(
    '"./knowledge-source-view.js"',
    JSON.stringify(dataModule(sourceViewSource)),
  );
const view = await import(dataModule(viewSource));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.attributes = new Map();
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.focused = false;
    this.hidden = false;
    this.textContent = "";
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  focus() {
    this.focused = true;
  }
}

class FakeDocument {
  constructor() {
    this.nodes = new Map();
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  getElementById(id) {
    return this.nodes.get(id) || null;
  }

  add(id, tagName = "div") {
    const node = new FakeElement(tagName, this);
    this.nodes.set(id, node);
    return node;
  }
}

function descendants(node, tagName) {
  const normalized = tagName.toUpperCase();
  const found = [];
  for (const child of node.children) {
    if (child.tagName === normalized) found.push(child);
    found.push(...descendants(child, normalized));
  }
  return found;
}

function installDocument() {
  const documentRef = new FakeDocument();
  for (const [id, tag] of [
    ["researchList", "div"],
    ["researchStatus", "p"],
    ["researchRefreshButton", "button"],
    ["researchSearchButton", "button"],
    ["researchDetailCard", "article"],
    ["researchDetailTitle", "h3"],
    ["researchDetailMeta", "p"],
    ["researchDetailContent", "pre"],
    ["researchDetailSources", "ul"],
    ["researchSourcesSection", "div"],
  ]) {
    documentRef.add(id, tag);
  }
  globalThis.document = documentRef;
  return documentRef;
}

test("renders research inventory as text and exposes only canonical IDs", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';

  view.renderResearchList([
    { id: 7, title: attack, tags: [attack], updated_at: "2026-08-01" },
    { id: "7;delete", title: "unsafe" },
  ]);

  const list = documentRef.getElementById("researchList");
  assert.equal(descendants(list, "img").length, 0);
  assert.equal(descendants(list, "button")[0].textContent, attack);
  assert.equal(descendants(list, "button")[0].dataset.researchNoteId, "7");
  assert.equal(descendants(list, "button")[1].dataset.researchDeleteId, "7");
});

test("renders note body and returned sources without executable HTML or links", () => {
  const documentRef = installDocument();
  const attack = '<script>alert("x")</script>';

  view.renderResearchDetail({
    title: attack,
    content: attack,
    tags: ["research"],
    sources: ["javascript:alert(1)"],
  });

  assert.equal(documentRef.getElementById("researchDetailTitle").textContent, attack);
  assert.equal(documentRef.getElementById("researchDetailContent").textContent, attack);
  const sources = documentRef.getElementById("researchDetailSources");
  assert.equal(descendants(sources, "a").length, 0);
  assert.equal(descendants(sources, "li")[0].textContent, "javascript:alert(1)");
  assert.equal(documentRef.getElementById("researchDetailCard").hidden, false);
});

test("renders signed vault research IDs without delete controls", () => {
  const documentRef = installDocument();
  view.renderResearchList([
    { id: -71, title: "R-001 · Demo", tags: ["rd-lab"], read_only: true },
  ]);

  const buttons = descendants(documentRef.getElementById("researchList"), "button");
  assert.equal(buttons.length, 1);
  assert.equal(buttons[0].dataset.researchNoteId, "-71");
});
