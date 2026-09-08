import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const recoverySource = await readFile(
  new URL(
    "../../src/interfaces/static/js/connection-recovery-view.js",
    import.meta.url,
  ),
  "utf8",
);
const { createConnectionRecoveryView } = await import(
  dataModule(recoverySource)
);

class FakeNode {
  constructor(tagName = "div") {
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.tagName = tagName.toUpperCase();
    this.textContent = "";
    this.type = "";
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  append(...children) {
    this.children.push(...children);
  }

  dispatch(type) {
    return this.listeners.get(type)?.({ currentTarget: this, type });
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }

  replaceChildren(...children) {
    this.children = [...children];
  }
}

const documentRef = Object.freeze({
  createElement: (tagName) => new FakeNode(tagName),
});

function descendants(node) {
  return [node, ...node.children.flatMap(descendants)];
}

function renderedText(container) {
  return descendants(container)
    .map((node) => node.textContent)
    .filter(Boolean)
    .join("\n");
}

function renderedButton(container) {
  return descendants(container).find((node) => node.tagName === "BUTTON");
}

test("auth_blocked renders exact safe copy and one Settings CTA", () => {
  const container = new FakeNode("section");
  let settingsOpens = 0;
  const view = createConnectionRecoveryView({
    container,
    documentRef,
    onOpenSettings() {
      settingsOpens += 1;
    },
  });

  view.renderAuthBlocked();

  assert.equal(container.hidden, false);
  assert.equal(
    container.children[0].dataset.connectionRecoveryState,
    "auth_blocked",
  );
  assert.equal(
    renderedText(container),
    [
      "Trang chính chưa kết nối",
      "Dữ liệu trên máy chưa được tải và không bị thay đổi. Hãy nhập mã kết nối trong Cài đặt.",
      "Mở cài đặt kết nối",
    ].join("\n"),
  );
  assert.equal(
    descendants(container).filter((node) => node.tagName === "BUTTON").length,
    1,
  );
  renderedButton(container).dispatch("click");
  assert.equal(settingsOpens, 1);
  assert.equal(
    renderedText(container).includes("canary-api-key-never-render"),
    false,
  );
});

test("offline copy is distinct and two clicks start at most one foreground retry", async () => {
  const container = new FakeNode("section");
  let releaseRetry;
  let retries = 0;
  const view = createConnectionRecoveryView({
    container,
    documentRef,
    onRetry: () => {
      retries += 1;
      return new Promise((resolve) => {
        releaseRetry = resolve;
      });
    },
  });

  view.renderOffline();
  const button = renderedButton(container);
  const firstRetry = button.dispatch("click");
  const secondRetry = button.dispatch("click");

  assert.equal(retries, 1);
  await secondRetry;
  assert.equal(button.disabled, true);
  assert.match(renderedText(container), /Không kết nối được với trợ lý/u);
  assert.match(renderedText(container), /Không có dữ liệu nào bị thay đổi/u);
  assert.doesNotMatch(renderedText(container), /Nhập mã kết nối/u);

  releaseRetry();
  await firstRetry;
  assert.equal(button.disabled, false);
  assert.equal(button.textContent, "Thử kết nối lại");
});

test("ready and destroy clear presentation and remove the active listener", () => {
  const container = new FakeNode("section");
  let settingsOpens = 0;
  const view = createConnectionRecoveryView({
    container,
    documentRef,
    onOpenSettings() {
      settingsOpens += 1;
    },
  });

  view.renderAuthBlocked();
  const staleButton = renderedButton(container);
  view.renderReady();
  staleButton.dispatch("click");
  assert.equal(settingsOpens, 0);
  assert.equal(container.hidden, true);
  assert.deepEqual(container.children, []);

  view.renderOffline();
  const offlineButton = renderedButton(container);
  view.destroy();
  offlineButton.dispatch("click");
  assert.equal(container.hidden, true);
  assert.equal(offlineButton.listeners.size, 0);
});
