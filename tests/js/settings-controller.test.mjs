import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const settings = await import(
  dataModule(
    await readFile(
      new URL("../../src/interfaces/static/js/settings.js", import.meta.url),
      "utf8",
    ),
  )
);

class FakeNode {
  constructor() {
    this.attributes = new Map();
    this.dataset = {};
    this.disabled = false;
    this.checked = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }

  click() {
    this.listeners.get("click")?.();
  }

  dispatch(type) {
    this.listeners.get(type)?.({ currentTarget: this, type });
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }
}

test("Settings explicitly enables optional voice and cleans its listener", async () => {
  const button = new FakeNode();
  const statusNode = new FakeNode();
  const nodes = new Map([
    ["enableSpeechFeaturesButton", button],
    ["settingsOptionalVoiceStatus", statusNode],
  ]);
  let current = {
    speechInput: false,
    speechOutput: false,
    state: "disabled",
    voiceCommand: false,
  };
  let initializeCalls = 0;
  let destroyCalls = 0;
  let subscriber = () => {};
  const voiceRuntime = {
    destroy() {
      destroyCalls += 1;
      current = { ...current, state: "disabled" };
      subscriber(current);
    },
    getStatus: () => current,
    async initialize() {
      initializeCalls += 1;
      current = {
        speechInput: true,
        speechOutput: true,
        state: "ready",
        voiceCommand: true,
      };
      subscriber(current);
      return current;
    },
    subscribeStatus(callback) {
      subscriber = callback;
      callback(current);
      return () => {
        subscriber = () => {};
      };
    },
  };
  const controller = settings.createSettingsController({
    documentRef: { getElementById: (id) => nodes.get(id) ?? null },
    voiceRuntime,
  });
  assert.equal(controller.initialize(), true);
  assert.equal(initializeCalls, 0);
  button.click();
  await Promise.resolve();
  assert.equal(initializeCalls, 1);
  assert.equal(button.attributes.get("aria-pressed"), "true");
  button.click();
  assert.equal(destroyCalls, 1);
  assert.equal(controller.destroy(), true);
  assert.equal(destroyCalls, 2);
  assert.equal(button.listeners.size, 0);
});

test("Settings switches cloudy and focus then resets to clean", () => {
  const option = new FakeNode();
  option.checked = true;
  option.value = "clean";
  const cloudyOption = new FakeNode();
  cloudyOption.value = "cloudy";
  const focusOption = new FakeNode();
  focusOption.value = "focus";
  const resetButton = new FakeNode();
  const statusNode = new FakeNode();
  const nodes = new Map([
    ["appearanceThemeClean", option],
    ["appearanceThemeCloudy", cloudyOption],
    ["appearanceThemeFocus", focusOption],
    ["resetAppearanceThemeButton", resetButton],
    ["appearanceThemeStatus", statusNode],
  ]);
  let subscriber = () => {};
  const persistCalls = [];
  let resetCalls = 0;
  let unsubscribeCalls = 0;
  const appearanceController = {
    persist(themeId) {
      persistCalls.push(themeId);
      subscriber({
        availableThemes: [
          { id: "clean", label: "Gọn gàng" },
          { id: "cloudy", label: "Mây Bông" },
          { id: "focus", label: "Tập trung" },
        ],
        persistence: "stored",
        source: "persist",
        themeId,
      });
    },
    reset() {
      resetCalls += 1;
      subscriber({
        availableThemes: [{ id: "clean", label: "Gọn gàng" }],
        persistence: "reset",
        source: "reset",
        themeId: "clean",
      });
    },
    subscribe(callback) {
      subscriber = callback;
      callback({
        availableThemes: [
          { id: "clean", label: "Gọn gàng" },
          { id: "cloudy", label: "Mây Bông" },
          { id: "focus", label: "Tập trung" },
        ],
        persistence: "default",
        source: "initialize",
        themeId: "clean",
      });
      return () => {
        unsubscribeCalls += 1;
        subscriber = () => {};
      };
    },
  };
  const controller = settings.createSettingsController({
    appearanceController,
    documentRef: { getElementById: (id) => nodes.get(id) ?? null },
  });

  assert.equal(controller.initialize(), true);
  assert.equal(option.checked, true);
  assert.match(statusNode.textContent, /Gọn gàng/u);
  option.checked = false;
  cloudyOption.checked = true;
  cloudyOption.dispatch("change");
  assert.deepEqual(persistCalls, ["cloudy"]);
  assert.match(statusNode.textContent, /Mây Bông/u);
  cloudyOption.checked = false;
  focusOption.checked = true;
  focusOption.dispatch("change");
  assert.deepEqual(persistCalls, ["cloudy", "focus"]);
  assert.match(statusNode.textContent, /Tập trung/u);
  resetButton.click();
  assert.equal(resetCalls, 1);
  subscriber({
    availableThemes: [{ id: "clean", label: "Gọn gàng" }],
    persistence: "synchronized",
    source: "storage",
    themeId: "clean",
  });
  assert.match(statusNode.textContent, /tab khác/u);

  assert.equal(controller.destroy(), true);
  assert.equal(unsubscribeCalls, 1);
  assert.equal(option.listeners.size, 0);
  assert.equal(cloudyOption.listeners.size, 0);
  assert.equal(focusOption.listeners.size, 0);
  assert.equal(resetButton.listeners.size, 0);
});
