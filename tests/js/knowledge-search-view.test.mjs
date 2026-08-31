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
      "../../src/interfaces/static/js/knowledge-search-view.js",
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
    ["knowledgeSearchResults", "div"],
    ["knowledgeSearchLanes", "div"],
    ["knowledgeSearchStatus", "p"],
    ["knowledgeSearchButton", "button"],
    ["knowledgeSearchQuery", "input"],
    ["knowledgeSearchMode", "select"],
  ]) {
    documentRef.add(id, tag);
  }
  globalThis.document = documentRef;
  return documentRef;
}

test("renders untrusted result fields strictly as text", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';

  view.renderKnowledgeSearchResults([
    {
      source_label: attack,
      match_type: "literal",
      title: attack,
      excerpt: `<script>${attack}</script>`,
      reference: attack,
    },
  ]);

  const container = documentRef.getElementById("knowledgeSearchResults");
  assert.equal(descendants(container, "img").length, 0);
  assert.equal(descendants(container, "script").length, 0);
  assert.ok(descendants(container, "h3")[0].textContent.includes(attack));
  assert.ok(descendants(container, "p").some((node) => node.textContent.includes(attack)));
});

test("shows each lane and its safe failure code", () => {
  const documentRef = installDocument();

  view.renderKnowledgeSearchLanes({
    literal: { status: "completed", result_count: 2, error_code: null },
    semantic_memory: {
      status: "failed",
      result_count: 0,
      error_code: "semantic_memory_failed",
    },
  });

  const values = documentRef
    .getElementById("knowledgeSearchLanes")
    .children.map((node) => node.textContent);
  assert.deepEqual(values, [
    "Literal: hoàn tất · 2 kết quả",
    "Semantic memory: lỗi · 0 kết quả · mã lỗi: semantic_memory_failed",
  ]);
});
