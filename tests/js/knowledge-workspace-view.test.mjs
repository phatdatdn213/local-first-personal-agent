import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/knowledge-workspace-view.js",
    import.meta.url,
  ),
  "utf8",
);
const workspaceView = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class FakeElement {
  constructor({ surface = null } = {}) {
    this.dataset = {};
    if (surface) this.dataset.knowledgeWorkspaceTab = surface;
    this.attributes = new Map();
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.tabIndex = 0;
    this.textContent = "";
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  dispatch(type) {
    this.listeners.get(type)?.();
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

function fixture() {
  const tabs = ["search", "answer", "library", "public_research"].map(
    (surface) => new FakeElement({ surface }),
  );
  const nodes = new Map(
    [
      "knowledgeSearchSurface",
      "askKnowledgeSurface",
      "research-library",
      "publicResearchSurface",
      "researchStartCloudButton",
      "publicResearchCapabilityStatus",
    ].map((id) => [id, new FakeElement()]),
  );
  return {
    nodes,
    tabs,
    documentRef: {
      getElementById(id) {
        return nodes.get(id) || null;
      },
      querySelectorAll() {
        return tabs;
      },
    },
  };
}

test("owns one visible surface and switches without changing feature state", () => {
  const { documentRef, nodes, tabs } = fixture();
  const view = workspaceView.createKnowledgeWorkspaceView({ documentRef });

  assert.equal(view.initialize(), true);
  assert.equal(view.initialize(), false);
  assert.equal(nodes.get("knowledgeSearchSurface").hidden, false);
  assert.equal(nodes.get("askKnowledgeSurface").hidden, true);

  tabs[1].dispatch("click");
  assert.equal(view.activeSurface(), "answer");
  assert.equal(nodes.get("knowledgeSearchSurface").hidden, true);
  assert.equal(nodes.get("askKnowledgeSurface").hidden, false);
  assert.equal(tabs[1].attributes.get("aria-selected"), "true");
});

test("keeps Cloud unavailable while reflecting Manual Public Research status", () => {
  const { documentRef, nodes } = fixture();
  const view = workspaceView.createKnowledgeWorkspaceView({ documentRef });

  view.setPublicResearchAvailability({ manualAvailable: false });
  assert.equal(nodes.get("researchStartCloudButton").disabled, true);
  assert.equal(
    nodes.get("researchStartCloudButton").dataset.cloudAvailable,
    "false",
  );
  assert.match(
    nodes.get("publicResearchCapabilityStatus").textContent,
    /Cloud API vẫn bị tắt và không thể chạy/u,
  );

  view.setPublicResearchAvailability({ manualAvailable: true });
  assert.equal(nodes.get("researchStartCloudButton").disabled, false);
  assert.equal(
    nodes.get("researchStartCloudButton").dataset.manualAvailable,
    "true",
  );
  assert.equal(
    nodes.get("researchStartCloudButton").dataset.cloudAvailable,
    "false",
  );
});
