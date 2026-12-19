import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const resourceActionsSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/resource-actions.js",
    import.meta.url,
  ),
  "utf8",
);
const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/todos.js", import.meta.url),
  "utf8",
);
const source = rawSource
  .replace(
    '"./todo-reminders.js?v=20260901-ux-refresh-1"',
    stub(`
      export const checkTodoReminders = (items) => globalThis.__tasksTest.reminderChecks.push(items);
      export const destroyTodoReminders = () => { globalThis.__tasksTest.reminderDestroyed += 1; };
      export const initializeTodoReminders = (options) => { globalThis.__tasksTest.reminderOptions.push(options); };
      export const setTodoReminder = async (id) => { globalThis.__tasksTest.reminderIds.push(id); };
    `),
  )
  .replace(
    '"./todo-catalog.js"',
    stub(`
      export const listActiveTodoOptions = () => globalThis.__tasksTest.options;
      export const replaceTodoCatalog = (items) => globalThis.__tasksTest.catalogs.push(items);
    `),
  )
  .replace('"./resource-actions.js"', JSON.stringify(dataModule(resourceActionsSource)))
  .replace(
    '"./refresh-guard.js"',
    stub("export const hasDirtyOrFocusedInput = () => globalThis.__tasksTest.dirty;"),
  )
  .replace(
    '"./todo-view.js?v=20260915-personal-os-ux-1"',
    stub(`
      export const TODO_VIEW_IDS = Object.freeze({
        createForm: "remoteTodoCreateForm",
        createTitle: "remoteTodoCreateTitle",
        createDescription: "remoteTodoCreateDescription",
        createDue: "remoteTodoCreateDue",
        createStatus: "remoteTodoCreateStatus",
      });
      export const renderTodos = (items, options) => globalThis.__tasksTest.renders.push({items, options});
      export const selectTodoFilter = () => {};
    `),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.document.getElementById(id);"),
  )
  .replace(
    '"./features/tasks/requests.js"',
    stub(`
      export const fetchTodos = async () => globalThis.__tasksTest.fetchedTodos;
      export const fetchRepeatRules = async () => [];
      export const stageTodoProposal = async (payload) => globalThis.__tasksTest.stageResult(payload);
    `),
  )
  .replace(
    '"./access-capabilities.js?v=20260916-todo-preview-1"',
    stub(`
      export const currentAccessCapabilities = () => globalThis.__tasksTest.capabilities;
      export const dashboardRequestAllowed = (path, options = {}) => {
        const method = options.method || "GET";
        if (globalThis.__tasksTest.capabilities?.profile === "tailnet_todo_write") {
          return method === "POST" && path === "/todos/proposals";
        }
        return true;
      };
    `),
  )
  .replace(
    '"./session.js"',
    stub(`
      export const rememberActiveSession = (id, mode) => globalThis.__tasksTest.sessions.push({id, mode});
    `),
  );
const todos = await import(dataModule(source));

function taskState(overrides = {}) {
  return {
    catalogs: [],
    capabilities: { profile: "local_full" },
    commands: [],
    dirty: false,
    fetchedTodos: [],
    options: [{ id: 1, title: "Synthetic" }],
    reminderChecks: [],
    reminderDestroyed: 0,
    reminderIds: [],
    reminderOptions: [],
    renders: [],
    sessions: [],
    stageResult: async () => { throw new Error("stage not configured"); },
    ...overrides,
  };
}

class FakeList {
  constructor() {
    this.listeners = new Map();
    this.hidden = false;
    this.value = "";
    this.disabled = false;
  }

  addEventListener(name, listener) {
    const listeners = this.listeners.get(name) || [];
    listeners.push(listener);
    this.listeners.set(name, listeners);
  }

  removeEventListener(name, listener) {
    const listeners = this.listeners.get(name) || [];
    this.listeners.set(name, listeners.filter((item) => item !== listener));
  }

  click(dataset) {
    for (const listener of this.listeners.get("click") || []) {
      listener({ target: { closest: () => ({ dataset }) } });
    }
  }

  emit(name, event = {}) {
    for (const listener of this.listeners.get(name) || []) listener(event);
  }

  querySelector() {
    return this.submitButton;
  }

  focus() {}
}

function installDocument() {
  const list = new FakeList();
  const form = new FakeList();
  form.submitButton = new FakeList("button");
  const title = new FakeList("input");
  const description = new FakeList("textarea");
  const due = new FakeList("input");
  const status = new FakeList("p");
  const elements = new Map([
    ["todos-list", list],
    ["remoteTodoCreateForm", form],
    ["remoteTodoCreateTitle", title],
    ["remoteTodoCreateDescription", description],
    ["remoteTodoCreateDue", due],
    ["remoteTodoCreateStatus", status],
  ]);
  globalThis.document = {
    activeElement: null,
    getElementById(id) {
      return elements.get(id) || null;
    },
  };
  list.form = form;
  list.elements = elements;
  return list;
}

test("Tasks controller preserves exact Todo commands and listener lifecycle", async () => {
  const list = installDocument();
  globalThis.__tasksTest = taskState();
  const controller = todos.createTodosController({
    onCommand: async (command) => globalThis.__tasksTest.commands.push(command),
  });

  assert.equal(controller.initialize(), true);
  assert.equal(controller.initialize(), false);
  assert.equal(list.listeners.get("click").length, 1);

  list.click({ todoAction: "complete_todo", todoId: "7" });
  list.click({ todoAction: "archive_todo", todoId: "8" });
  list.click({ todoAction: "delete_todo", todoId: "9" });
  list.click({ todoAction: "restore_archived_todo", todoId: "10" });
  list.click({ setTodoReminder: "11" });
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.deepEqual(globalThis.__tasksTest.commands, [
    "complete_todo #7",
    "archive_todo #8",
    "delete_todo #9",
    "restore_archived_todo #10",
  ]);
  assert.deepEqual(globalThis.__tasksTest.reminderIds, [11]);
  assert.equal(controller.destroy(), true);
  assert.equal(controller.destroy(), false);
  assert.equal(list.listeners.get("click").length, 0);
  assert.equal(globalThis.__tasksTest.reminderDestroyed, 1);
});

test("Tasks empty CTA only opens the existing creation surface", async () => {
  const list = installDocument();
  globalThis.__tasksTest = taskState();
  let opens = 0;
  const controller = todos.createTodosController({
    onCommand: async (command) => globalThis.__tasksTest.commands.push(command),
    onOpenCreate: () => { opens += 1; },
  });
  controller.initialize();

  list.click({ todoEmptyAction: "create" });
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.equal(opens, 1);
  assert.deepEqual(globalThis.__tasksTest.commands, []);
  assert.deepEqual(globalThis.__tasksTest.reminderIds, []);
  controller.destroy();
});

test("background Tasks refresh keeps a draft while updating catalog and reminders", () => {
  installDocument();
  const items = [{ id: 7, title: "Synthetic", status: "active" }];
  globalThis.__tasksTest = taskState({ dirty: true });
  const controller = todos.createTodosController();
  controller.initialize();

  assert.deepEqual(controller.refresh(items, { background: true }), {
    options: globalThis.__tasksTest.options,
    preservedDraft: true,
    todos: items,
  });
  assert.deepEqual(globalThis.__tasksTest.catalogs, [items]);
  assert.deepEqual(globalThis.__tasksTest.reminderChecks, [items]);
  assert.deepEqual(globalThis.__tasksTest.renders, []);
  controller.destroy();
});

test("Tasks refresh reveals remote create after capability loads", () => {
  const list = installDocument();
  globalThis.__tasksTest = taskState({ capabilities: null });
  const controller = todos.createTodosController();
  controller.initialize();
  assert.equal(list.form.hidden, true);

  globalThis.__tasksTest.capabilities = { profile: "tailnet_todo_write" };
  controller.refresh([]);

  assert.equal(list.form.hidden, false);
  controller.destroy();
});

test("foreground Tasks refresh renders and request path stays read-only", async () => {
  installDocument();
  const items = [{ id: 12, title: "Fetched", status: "active" }];
  globalThis.__tasksTest = taskState({ fetchedTodos: items });
  assert.deepEqual(
    todos.applyTodos(await todos.fetchTodos()).options,
    globalThis.__tasksTest.options,
  );
  assert.deepEqual(globalThis.__tasksTest.renders, [{
    items,
    options: { allowCreate: true, allowMutations: true, allowDeleteManagement: true },
  }]);
  const requestSource = await readFile(
    new URL("../../src/interfaces/static/js/features/tasks/requests.js", import.meta.url),
    "utf8",
  );
  assert.match(requestSource, /api\("\/todos\?status=all"\)/u);
  assert.match(requestSource, /"\/todos\/proposals"/u);
  assert.match(requestSource, /omitSession:\s*true/u);
});

test("TAILNET_TODO_WRITE stages exact preview without chat or stale session", async () => {
  const list = installDocument();
  const approvals = [];
  globalThis.__tasksTest = taskState({
    capabilities: { profile: "tailnet_todo_write" },
    stageResult: async (payload) => ({
      pending_approval: { id: "approval-1", allow_always: false },
      session_id: "fresh-session",
      payload,
    }),
  });
  const controller = todos.createTodosController({
    approvalPort: {
      captureSource() {},
      render(items) { approvals.push(items); },
    },
    onCommand: async (command) => globalThis.__tasksTest.commands.push(command),
  });
  controller.initialize();
  list.elements.get("remoteTodoCreateTitle").value = "Todo người dùng muốn tạo";
  list.elements.get("remoteTodoCreateDescription").value = "";
  list.form.emit("submit", { preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.deepEqual(globalThis.__tasksTest.sessions, [
    { id: "fresh-session", mode: "local_assistant" },
  ]);
  assert.deepEqual(approvals, [[{ id: "approval-1", allow_always: false }]]);
  assert.deepEqual(globalThis.__tasksTest.commands, []);
  controller.destroy();
});

test("app composes Tasks and Inbox only through the registry controllers", async () => {
  const [app, tasksFeature, inboxFeature] = await Promise.all([
    readFile(new URL("../../src/interfaces/static/js/app.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/tasks/index.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/inbox/index.js", import.meta.url), "utf8"),
  ]);
  assert.match(app, /createTasksFeature\(/u);
  assert.match(app, /createInboxFeature\(/u);
  assert.doesNotMatch(app, /\binitializeTodos\(/u);
  assert.doesNotMatch(app, /\binitializeInbox\(/u);
  assert.match(tasksFeature, /mountPoint:\s*"#todos"/u);
  assert.match(tasksFeature, /createTodosController/u);
  assert.match(tasksFeature, /onOpenCreate/u);
  assert.match(tasksFeature, /mountTodoView/u);
  assert.match(
    app,
    /import\s*\{\s*element\s*\}\s*from\s*["']\.\/ui\.js["']/u,
  );
  assert.match(app, /onOpenCreate:\s*openTodoCreateSurface/u);
  assert.match(inboxFeature, /mountPoint:\s*"#inbox"/u);
  assert.match(inboxFeature, /createInboxController/u);
  assert.match(inboxFeature, /mountInboxView/u);
  assert.doesNotMatch(rawSource, /export function initializeTodos/u);
  assert.doesNotMatch(
    await readFile(new URL("../../src/interfaces/static/js/inbox.js", import.meta.url), "utf8"),
    /export function initializeInbox/u,
  );
});

test("complete preview reports pending and failure without duplicate request or chat", async () => {
  const list = installDocument();
  globalThis.__tasksTest = taskState({
    capabilities: { profile: "tailnet_work_write", remoteWriteCapabilities: { todoComplete: true } },
  });
  let rejectRequest;
  const requests = [];
  const button = { dataset: { todoAction: "complete_todo", todoId: "7" }, disabled: false };
  const controller = todos.createTodosController({
    stageProposal(payload) {
      requests.push(payload);
      return new Promise((resolve, reject) => { rejectRequest = reject; });
    },
    onCommand() { assert.fail("completion must not invoke chat"); },
  });
  controller.initialize();
  const click = () => list.emit("click", { target: { closest: () => button } });
  click();
  click();
  assert.equal(button.disabled, true);
  assert.match(list.elements.get("remoteTodoCreateStatus").textContent, /Đang chuẩn bị/u);
  assert.deepEqual(requests, [{ action: "complete_todo", todo_id: 7 }]);
  rejectRequest(new Error("Synthetic transport failure"));
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(button.disabled, false);
  assert.match(list.elements.get("remoteTodoCreateStatus").textContent, /Kiểm tra mục Hành động trước khi gửi lại/u);
  assert.equal(requests.length, 1);
  controller.destroy();
});

test("complete preview opens approval only after staging and keeps business writes deferred", async () => {
  const list = installDocument();
  globalThis.__tasksTest = taskState({
    capabilities: { profile: "tailnet_work_write", remoteWriteCapabilities: { todoComplete: true } },
  });
  let resolveRequest;
  const rendered = [];
  const controller = todos.createTodosController({
    stageProposal: () => new Promise(resolve => { resolveRequest = resolve; }),
    approvalPort: { captureSource() {}, render(items) { rendered.push(items); }, trackStatus() {} },
    onCommand() { assert.fail("completion must not invoke chat"); },
  });
  controller.initialize();
  list.click({ todoAction: "complete_todo", todoId: "7" });
  assert.equal(rendered.length, 0);
  resolveRequest({ session_id: "synthetic", pending_approval: { id: "synthetic-preview" } });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(rendered, [[{ id: "synthetic-preview" }]]);
  assert.match(list.elements.get("remoteTodoCreateStatus").textContent, /Chưa có dữ liệu nào bị thay đổi/u);
  controller.destroy();
});
