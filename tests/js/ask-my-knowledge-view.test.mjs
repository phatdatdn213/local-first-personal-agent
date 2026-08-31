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
      "../../src/interfaces/static/js/ask-my-knowledge-view.js",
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
    this.textContent = "";
    this.tabIndex = 0;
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
  const values = [];
  for (const child of node.children) {
    if (child.tagName === normalized) values.push(child);
    values.push(...descendants(child, normalized));
  }
  return values;
}

function installDocument() {
  const documentRef = new FakeDocument();
  for (const [id, tag] of [
    ["askKnowledgeResult", "div"],
    ["askKnowledgeButton", "button"],
    ["askKnowledgeQuestion", "input"],
    ["askKnowledgeMode", "select"],
    ["askKnowledgeStatus", "p"],
  ]) {
    documentRef.add(id, tag);
  }
  globalThis.document = documentRef;
  return documentRef;
}

test("renders model answer, claims and local source metadata as text only", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';

  view.renderAskKnowledgeResult({
    status: "answered",
    answer: attack,
    claims: [
      {
        claim_id: "c1",
        text: `<script>${attack}</script>`,
        source_references: ["k1", "source-not-in-context"],
      },
    ],
    sources: [
      {
        source_id: "k1",
        source_label: attack,
        title: attack,
        reference: attack,
      },
    ],
    limitations: [attack],
  });

  const container = documentRef.getElementById("askKnowledgeResult");
  assert.equal(descendants(container, "img").length, 0);
  assert.equal(descendants(container, "script").length, 0);
  assert.ok(descendants(container, "p").some((node) => node.textContent.includes(attack)));
  assert.ok(descendants(container, "h3")[0].textContent.includes(attack));
  assert.ok(descendants(container, "p").some((node) => node.textContent === "Nguồn: k1"));
  assert.doesNotMatch(
    descendants(container, "p").map((node) => node.textContent).join("\n"),
    /source-not-in-context/u,
  );
  assert.equal(container.tabIndex, -1);
  assert.equal(container.focused, true);
});

test("returns keyboard focus to an empty grounded result", () => {
  const documentRef = installDocument();

  view.renderAskKnowledgeResult({
    status: "no_context",
    limitations: ["Không có context synthetic."],
  });

  const container = documentRef.getElementById("askKnowledgeResult");
  assert.equal(container.tabIndex, -1);
  assert.equal(container.focused, true);
});

test("qualification state controls every Answer input", () => {
  const documentRef = installDocument();

  view.setAskKnowledgeEnabled(false);
  assert.equal(documentRef.getElementById("askKnowledgeButton").disabled, true);
  assert.equal(documentRef.getElementById("askKnowledgeQuestion").disabled, true);
  assert.equal(documentRef.getElementById("askKnowledgeMode").disabled, true);

  view.setAskKnowledgeEnabled(true);
  assert.equal(documentRef.getElementById("askKnowledgeButton").disabled, false);
  assert.equal(documentRef.getElementById("askKnowledgeQuestion").disabled, false);
  assert.equal(documentRef.getElementById("askKnowledgeMode").disabled, false);
});
