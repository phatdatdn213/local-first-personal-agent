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

  dispatch(type, event) {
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

test("moves selection and focus with the keyboard", () => {
  const { documentRef, nodes, tabs } = fixture();
  const view = workspaceView.createKnowledgeWorkspaceView({ documentRef });
  view.initialize();
  let prevented = 0;
  const press = (tab, key) => tab.dispatch("keydown", {
    key,
    preventDefault() { prevented += 1; },
  });

  press(tabs[0], "ArrowLeft");
  assert.equal(view.activeSurface(), "public_research");
  assert.equal(nodes.get("publicResearchSurface").hidden, false);
  assert.equal(tabs[3].focused, true);
  assert.deepEqual(tabs.map((tab) => tab.tabIndex), [-1, -1, -1, 0]);

  press(tabs[3], "ArrowRight");
  assert.equal(view.activeSurface(), "search");
  press(tabs[0], "End");
  assert.equal(view.activeSurface(), "public_research");
  press(tabs[3], "Home");
  assert.equal(view.activeSurface(), "search");
  press(tabs[0], "Tab");
  assert.equal(prevented, 4);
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
    /Dịch vụ bên ngoài vẫn bị tắt/u,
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
