import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const moduleUrl = (source) =>
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const source = await readFile(new URL(
  "../../src/interfaces/static/js/features/settings/data-deletion.js", import.meta.url,
), "utf8");
const { mountDataDeletion } = await import(moduleUrl(source
  .replace('"../../api.js"', JSON.stringify(moduleUrl(
    "export const api = (...args) => globalThis.deletionFixture.api(...args);",
  )))
  .replace('"../../access-capabilities.js?v=20260916-todo-preview-1"', JSON.stringify(moduleUrl(
    "export const currentAccessCapabilities = () => ({}); export const dashboardRequestAllowed = () => globalThis.deletionFixture.allowed;",
  )))
  .replace('"../../session.js"', JSON.stringify(moduleUrl(
    "export const rememberActiveSession = (...args) => globalThis.deletionFixture.sessions.push(args);",
  )))
  .replace('"../../state.js"', JSON.stringify(moduleUrl("export const state = { authRevision: 1 };")))));

class Node extends EventTarget {
  children = [];
  value = "";
  append(node) { this.children.push(node); }
  replaceChildren(...children) { this.children = children; this.value = ""; }
}

test("selected group and row stage exact proposals only after a preview click", async () => {
  const names = ["Group", "Item", "One", "All", "Prev", "Next", "Status", "History"];
  const nodes = Object.fromEntries(names.map((name) => [name, new Node()]));
  const root = new Node();
  root.open = true;
  root.ownerDocument = { createElement: () => new Node() };
  root.querySelector = (selector) => nodes[selector.slice("#dataDeletion".length)];
  const requests = [];
  const approvals = [];
  globalThis.deletionFixture = {
    allowed: false, sessions: [],
    async api(path, options) {
      if (path.endsWith("/history")) return { items: [{
        action_id: "receipt-1", group_name: "inbox", item_count: 1,
        state: "completed", backup_id: "backup-1", updated_at: "2026-11-30T01:00:00Z",
      }] };
      requests.push({ path, options });
      if (!options) return { items: [{ id: 4, label: "<synthetic>" }], has_more: false };
      return { session_id: "synthetic-session", pending_approval: { id: "synthetic-action" } };
    },
  };
  const binding = mountDataDeletion(root, {
    captureSource: () => {},
    render: (items) => approvals.push(...items),
  });
  nodes.Group.value = "inbox";
  nodes.Group.options = [{ value: "inbox", text: "Hộp nhận" }];
  await binding.refresh();
  assert.deepEqual(requests, []);
  assert.equal(root.hidden, true);
  nodes.All.dispatchEvent(new Event("click"));
  assert.deepEqual(requests, []);
  globalThis.deletionFixture.allowed = true;
  await binding.refresh();
  assert.equal(nodes.Item.children[1].textContent, "#4 · <synthetic>");
  assert.match(nodes.History.children[0].children[0].textContent, /Đã xóa.*Sao lưu: backup-1/u);
  assert.equal(nodes.One.disabled, true);
  nodes.Item.value = "4";
  nodes.One.dispatchEvent(new Event("click"));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(requests[1].options.isolatedProposal, true);
  assert.deepEqual(JSON.parse(requests[1].options.body), { group: "inbox", item_id: 4 });
  assert.equal(requests.length, 2);
  assert.equal(nodes.All.disabled, false);
  nodes.All.dispatchEvent(new Event("click"));
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(JSON.parse(requests[2].options.body), { group: "inbox", confirmation: "XÓA TOÀN BỘ" });
  assert.equal(approvals.length, 2);
  binding.destroy();
  delete globalThis.deletionFixture;
});
