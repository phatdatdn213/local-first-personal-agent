import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const stateUrl = dataModule(
  await readFile(
    new URL(
      "../../src/interfaces/static/js/speech-input-state.js",
      import.meta.url,
    ),
    "utf8",
  ),
);
const adapterUrl = dataModule(
  await readFile(
    new URL(
      "../../src/interfaces/static/js/speech-recognition-adapter.js",
      import.meta.url,
    ),
    "utf8",
  ),
);
const navigationUrl = dataModule(
  await readFile(
    new URL(
      "../../src/interfaces/static/js/navigation.js",
      import.meta.url,
    ),
    "utf8",
  ),
);
const controllerSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/speech-input.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./speech-input-state.js"', JSON.stringify(stateUrl))
  .replace('"./speech-recognition-adapter.js"', JSON.stringify(adapterUrl))
  .replace('"./navigation.js"', JSON.stringify(navigationUrl));
const speech = await import(dataModule(controllerSource));

class FakeEvent {
  constructor(type, options = {}) {
    this.bubbles = options.bubbles === true;
    this.type = type;
    this.target = null;
  }
}

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    const callbacks = this.listeners.get(type) ?? [];
    callbacks.push(callback);
    this.listeners.set(type, callbacks);
  }

  removeEventListener(type, callback) {
    const callbacks = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      callbacks.filter((candidate) => candidate !== callback),
    );
  }

  dispatchEvent(event) {
    event.target ??= this;
    for (const callback of [...(this.listeners.get(event.type) ?? [])]) {
      callback(event);
    }
    if (event.bubbles && this.parentNode) this.parentNode.dispatchEvent(event);
    return true;
  }
}

class FakeElement extends FakeEventTarget {
  constructor(tagName, ownerDocument) {
    super();
    this.attributes = new Map();
    this.checked = false;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.id = "";
    this.labels = [];
    this.maxLength = -1;
    this.ownerDocument = ownerDocument;
    this.parentNode = null;
    this.placeholder = "";
    this.readOnly = false;
    this.selectionEnd = 0;
    this.selectionStart = 0;
    this.tagName = tagName.toUpperCase();
    this.textContent = "";
    this.title = "";
    this.type = this.tagName === "INPUT" ? "text" : "";
    this.value = "";
    this.classList = {
      toggle: (name, force) => {
        const values = new Set(this.className.split(/\s+/u).filter(Boolean));
        if (force) values.add(name);
        else values.delete(name);
        this.className = [...values].join(" ");
      },
    };
  }

  get isConnected() {
    return this.ownerDocument.contains(this);
  }

  append(...nodes) {
    for (const node of nodes) this.appendChild(node);
  }

  appendChild(node) {
    if (node.parentNode) node.parentNode.removeChild(node);
    node.parentNode = this;
    this.children.push(node);
    return node;
  }

  closest(selector) {
    if (selector !== "[hidden]") return null;
    let current = this;
    while (current) {
      if (current.hidden === true) return current;
      current = current.parentNode;
    }
    return null;
  }

  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }

  insertBefore(node, reference) {
    if (node.parentNode) node.parentNode.removeChild(node);
    const index = this.children.indexOf(reference);
    node.parentNode = this;
    if (index < 0) this.children.push(node);
    else this.children.splice(index, 0, node);
    return node;
  }

  matches(selector) {
    return (
      selector === '[data-speech-input="true"]' &&
      this.dataset.speechInput === "true"
    );
  }

  querySelectorAll(selector) {
    const matches = [];
    for (const child of this.children) {
      if (child.matches(selector)) matches.push(child);
      matches.push(...child.querySelectorAll(selector));
    }
    return matches;
  }

  remove() {
    this.parentNode?.removeChild(this);
  }

  removeChild(node) {
    const index = this.children.indexOf(node);
    if (index >= 0) this.children.splice(index, 1);
    node.parentNode = null;
    return node;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
}

class FakeDocument extends FakeEventTarget {
  constructor() {
    super();
    this.body = new FakeElement("body", this);
    this.hidden = false;
  }

  contains(node) {
    if (node === this.body) return true;
    let current = node?.parentNode;
    while (current) {
      if (current === this.body) return true;
      current = current.parentNode;
    }
    return false;
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  getElementById(id) {
    const find = (node) => {
      if (node.id === id) return node;
      for (const child of node.children) {
        const found = find(child);
        if (found) return found;
      }
      return null;
    };
    return find(this.body);
  }

  querySelectorAll(selector) {
    return this.body.querySelectorAll(selector);
  }
}

class FakeMutationObserver {
  static latest = null;

  constructor(callback) {
    this.callback = callback;
    FakeMutationObserver.latest = this;
  }

  disconnect() {
    this.disconnected = true;
  }

  emit(records) {
    this.callback(records);
  }

  observe() {}
}

function add(documentRef, id, tagName = "div", parent = documentRef.body) {
  const node = documentRef.createElement(tagName);
  node.id = id;
  parent.appendChild(node);
  return node;
}

function createAdapter({
  availability = "available",
  availabilityError = false,
  supported = true,
} = {}) {
  const sessions = [];
  return {
    adapter: {
      supported,
      async availability() {
        if (availabilityError) throw new Error("adapter failure");
        return availability;
      },
      async install() {
        return true;
      },
      createSession(callbacks) {
        const session = {
          abortCount: 0,
          callbacks,
          start() {
            callbacks.onStart?.();
            return true;
          },
          stop() {
            callbacks.onEnd?.();
          },
          abort() {
            this.abortCount += 1;
          },
        };
        sessions.push(session);
        return session;
      },
    },
    sessions,
  };
}

function fixture(adapterOptions = {}, controllerOptions = {}) {
  const documentRef = new FakeDocument();
  const windowRef = new FakeEventTarget();
  windowRef.Event = FakeEvent;
  windowRef.MutationObserver = FakeMutationObserver;
  const status = add(documentRef, "speechInputStatus", "span");
  const language = add(documentRef, "speechInputLanguage", "select");
  language.value = "vi-VN";
  const install = add(documentRef, "installSpeechLanguageButton", "button");
  const stop = add(documentRef, "stopSpeechInputButton", "button");
  const form = add(documentRef, "form", "form");
  const chat = add(documentRef, "chatInput", "input", form);
  chat.dataset.speechInput = "true";
  chat.value = "Xin";
  chat.selectionStart = chat.value.length;
  chat.selectionEnd = chat.value.length;
  chat.maxLength = 100;
  const note = add(documentRef, "noteInput", "textarea", form);
  note.dataset.speechInput = "true";
  note.maxLength = 100;
  const secret = add(documentRef, "apiKey", "input", form);
  secret.type = "password";
  secret.dataset.speechInput = "off";
  const machineJson = add(documentRef, "cloudResultInput", "textarea", form);
  machineJson.dataset.speechInput = "off";
  const created = createAdapter(adapterOptions);
  const controller = speech.createSpeechInputController({
    adapter: created.adapter,
    documentRef,
    MutationObserverClass: FakeMutationObserver,
    windowRef,
    ...controllerOptions,
  });
  return {
    ...created,
    chat,
    controller,
    documentRef,
    form,
    install,
    language,
    machineJson,
    note,
    secret,
    status,
    stop,
    windowRef,
  };
}

async function flush() {
  await Promise.resolve();
  await Promise.resolve();
}

function microphoneButton(control) {
  return control.parentNode.children[1];
}

function finalResult(transcript) {
  return [{ 0: { transcript }, isFinal: true }];
}

function trackPropertyWrites(node, property) {
  let value = node[property];
  let writes = 0;
  Object.defineProperty(node, property, {
    configurable: true,
    get() {
      return value;
    },
    set(next) {
      writes += 1;
      value = next;
    },
  });
  return () => writes;
}

test("decorates only allowlisted fields and commits final text without submit", async () => {
  const view = fixture();
  let inputEvents = 0;
  let submitEvents = 0;
  view.form.addEventListener("input", () => {
    inputEvents += 1;
  });
  view.form.addEventListener("submit", () => {
    submitEvents += 1;
  });
  view.controller.initialize();
  await flush();

  const chatButton = microphoneButton(view.chat);
  assert.equal(chatButton.type, "button");
  assert.equal(chatButton.disabled, false);
  assert.equal(view.secret.parentNode, view.form);
  assert.equal(view.machineJson.parentNode, view.form);

  chatButton.dispatchEvent(new FakeEvent("click"));
  assert.equal(chatButton.getAttribute("aria-pressed"), "true");
  view.sessions[0].callbacks.onResult(finalResult("chào bạn"));
  assert.equal(view.chat.value, "Xin chào bạn");
  assert.equal(inputEvents, 1);
  assert.equal(submitEvents, 0);

  chatButton.dispatchEvent(new FakeEvent("click"));
  assert.equal(chatButton.getAttribute("aria-pressed"), "false");
  assert.match(view.status.textContent, /Đã dừng nghe/u);
});

test("keeps one active field and ignores late events from an aborted session", async () => {
  const view = fixture();
  view.controller.initialize();
  await flush();
  const chatButton = microphoneButton(view.chat);
  const noteButton = microphoneButton(view.note);

  chatButton.dispatchEvent(new FakeEvent("click"));
  const oldSession = view.sessions[0];
  noteButton.dispatchEvent(new FakeEvent("click"));
  assert.equal(oldSession.abortCount, 1);
  assert.equal(noteButton.getAttribute("aria-pressed"), "true");

  oldSession.callbacks.onResult(finalResult("không được ghi"));
  assert.equal(view.chat.value, "Xin");
  view.sessions[1].callbacks.onResult(finalResult("ghi chú mới"));
  assert.equal(view.note.value, "ghi chú mới");

  view.note.value = "người dùng tự sửa";
  view.note.dispatchEvent(new FakeEvent("input", { bubbles: true }));
  assert.equal(view.sessions[1].abortCount, 1);
  assert.match(view.status.textContent, /sửa bằng tay/u);
});

test("enhances dynamic fields once and stops when their section is hidden", async () => {
  const view = fixture();
  view.controller.initialize();
  await flush();
  const section = add(view.documentRef, "dynamicSection", "div");
  const dynamic = add(view.documentRef, "dynamicSpeech", "textarea", section);
  dynamic.dataset.speechInput = "true";
  dynamic.maxLength = 50;
  FakeMutationObserver.latest.emit([{ addedNodes: [section] }]);
  assert.equal(dynamic.dataset.speechEnhanced, "true");
  assert.equal(view.controller.enhance(section), 0);

  microphoneButton(dynamic).dispatchEvent(new FakeEvent("click"));
  const session = view.sessions.at(-1);
  section.hidden = true;
  FakeMutationObserver.latest.emit([{ addedNodes: [] }]);
  assert.equal(session.abortCount, 1);
  assert.match(view.status.textContent, /không còn khả dụng/u);
});

test("unsupported browsers keep manual input available and never record", async () => {
  const view = fixture({ supported: false });
  view.controller.initialize();
  await flush();

  const button = microphoneButton(view.chat);
  assert.equal(button.disabled, true);
  assert.equal(view.sessions.length, 0);
  assert.match(view.status.textContent, /chưa hỗ trợ/u);
  assert.equal(view.chat.disabled, false);
});

test("mutation callbacks do not rewrite their own observed controls", async () => {
  const view = fixture();
  view.controller.initialize();
  await flush();
  const button = microphoneButton(view.chat);
  const buttonDisabledWrites = trackPropertyWrites(button, "disabled");
  const buttonTextWrites = trackPropertyWrites(button, "textContent");
  const stopHiddenWrites = trackPropertyWrites(view.stop, "hidden");

  FakeMutationObserver.latest.emit([{ addedNodes: [] }]);

  assert.equal(buttonDisabledWrites(), 0);
  assert.equal(buttonTextWrites(), 0);
  assert.equal(stopHiddenWrites(), 0);
});

test("missing or partial toolbar markup fails closed without breaking inputs", () => {
  const documentRef = new FakeDocument();
  const windowRef = new FakeEventTarget();
  windowRef.Event = FakeEvent;
  const form = add(documentRef, "form", "form");
  const input = add(documentRef, "chatInput", "input", form);
  input.dataset.speechInput = "true";
  add(documentRef, "speechInputStatus", "span");
  const controller = speech.createSpeechInputController({
    adapter: createAdapter({ supported: false }).adapter,
    documentRef,
    MutationObserverClass: FakeMutationObserver,
    windowRef,
  });

  assert.equal(controller.initialize(), false);
  assert.equal(input.parentNode, form);
  assert.doesNotThrow(() => controller.destroy());
});

test("availability rejection becomes a safe unavailable state", async () => {
  const view = fixture({ availabilityError: true });

  assert.equal(view.controller.initialize(), true);
  await flush();

  assert.match(view.status.textContent, /chưa có gói/iu);
  assert.equal(microphoneButton(view.chat).disabled, true);
});

test("panel changes and terminal errors abort without accepting late text", async () => {
  const view = fixture();
  view.controller.initialize();
  await flush();
  const button = microphoneButton(view.chat);

  button.dispatchEvent(new FakeEvent("click"));
  const panelSession = view.sessions[0];
  view.windowRef.dispatchEvent(new FakeEvent("dashboard:panelchange"));
  assert.equal(panelSession.abortCount, 1);
  panelSession.callbacks.onResult(finalResult("không được ghi"));
  assert.equal(view.chat.value, "Xin");

  button.dispatchEvent(new FakeEvent("click"));
  const errorSession = view.sessions[1];
  errorSession.callbacks.onError("not-allowed");
  assert.equal(errorSession.abortCount, 1);
  assert.equal(button.getAttribute("aria-pressed"), "false");
  errorSession.callbacks.onResult(finalResult("cũng không được ghi"));
  assert.equal(view.chat.value, "Xin");
});

test("yields microphone ownership before dictation and exposes safe abort", async () => {
  let beforeStarts = 0;
  const view = fixture({}, {
    onBeforeStart() {
      beforeStarts += 1;
    },
  });
  view.controller.initialize();
  await flush();
  const button = microphoneButton(view.chat);

  button.dispatchEvent(new FakeEvent("click"));
  assert.equal(beforeStarts, 1);
  assert.equal(view.sessions.length, 1);
  assert.equal(view.controller.abort(""), true);
  assert.equal(view.sessions[0].abortCount, 1);
  assert.equal(button.getAttribute("aria-pressed"), "false");
  assert.equal(view.controller.abort(""), false);
});

test("does not start dictation when microphone ownership transfer is refused", async () => {
  const view = fixture({}, { onBeforeStart: () => false });
  view.controller.initialize();
  await flush();

  microphoneButton(view.chat).dispatchEvent(new FakeEvent("click"));

  assert.equal(view.sessions.length, 0);
  assert.match(view.status.textContent, /chức năng khác/u);
});
