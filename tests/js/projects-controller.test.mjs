import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/projects.js", import.meta.url),
  "utf8",
);
const source = rawSource
  .replace(
    '"./features/projects/requests.js"',
    stub(`
      export const fetchProjectDetail = (...args) => globalThis.__projectTest.requests.fetchDetail(...args);
      export const fetchProjectPage = (...args) => globalThis.__projectTest.requests.fetchPage(...args);
      export const fetchProjectSchema = (...args) => globalThis.__projectTest.requests.fetchSchema(...args);
      export const fetchProjectTodos = (...args) => globalThis.__projectTest.requests.fetchTodos(...args);
      export const stageProjectAction = (...args) => globalThis.__projectTest.requests.stageAction(...args);
    `),
  )
  .replace(
    '"./access-capabilities.js?v=20260831-phase26-release-1"',
    stub("export const dashboardRequestAllowed = () => true;"),
  )
  .replace(
    '"./project-view.js"',
    stub(`
      const call = (name, ...args) => globalThis.__projectTest.view.push([name, ...args]);
      export const hideProjectEmptyState = () => call("hide-empty");
      export const hideProjectDetail = () => call("hide");
      export const renderProjectDetail = (...args) => call("detail", ...args);
      export const renderProjectPage = (...args) => {
        call("page", ...args);
        globalThis.__projectTest.selectProject = args[2];
        return { hasMore: false, limit: 25, offset: 0 };
      };
      export const renderProjectTodoOptions = (value) => call("todos", value);
      export const setProjectsEnabled = (value) => call("enabled", value);
    `),
  )
  .replace(
    '"./session.js"',
    stub("export const rememberActiveSession = (...args) => globalThis.__projectTest.sessions.push(args);"),
  )
  .replace(
    '"./ui.js"',
    stub("export const element = (id) => globalThis.document.getElementById(id);"),
  );
const projects = await import(dataModule(source));

const approvalPort = {
  render(items) {
    globalThis.__projectTest.approvals.push(items);
  },
};

class FakeElement {
  constructor() {
    this.dataset = {};
    this.disabled = false;
    this.hidden = false;
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
  }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  removeEventListener(name, callback) {
    if (this.listeners.get(name) === callback) this.listeners.delete(name);
  }
  querySelectorAll() { return []; }
}

function installDocument() {
  const ids = [
    "projectsStatus", "createProjectForm", "updateProjectForm",
    "createMilestoneForm", "linkProjectTodoForm", "projectDetail",
    "refreshProjectsButton", "projectStatusFilter", "projectsPreviousButton",
    "projectsNextButton", "projectsList", "createProjectTitle", "createProjectGoal",
    "createProjectDescription", "createProjectDue", "updateProjectTitle",
    "createProjectDataClass", "changeProjectDataClassForm", "projectDataClass",
    "updateProjectGoal", "updateProjectDescription", "updateProjectDue",
    "milestoneSequence", "milestoneTitle", "milestoneDue", "projectTodoSelect",
    "projectMilestoneSelect",
  ];
  const nodes = new Map(ids.map((id) => [id, new FakeElement()]));
  globalThis.document = { getElementById(id) { return nodes.get(id); } };
  return nodes;
}

test("stages one exact Project action and only renders an approval", async () => {
  installDocument();
  const payloads = [];
  globalThis.__projectTest = {
    approvals: [],
    sessions: [],
    view: [],
    requests: {
      canStageAction() { return true; },
      async stageAction(payload) {
        payloads.push(payload);
        return {
          session_id: "session-1",
          pending_approval: { id: "approval-1", presentation: { title: "Tạo Project" } },
        };
      },
    },
  };
  const controller = projects.createProjectsController({ approvalPort });
  assert.equal(controller.initialize(), true);
  assert.equal(controller.initialize(), false);
  const payload = {
    action: "create_project",
    title: "Synthetic",
    goal: "No model",
    description: "",
    due_at: null,
  };
  assert.equal(await controller.stageAction(payload), true);
  assert.deepEqual(payloads, [payload]);
  assert.deepEqual(globalThis.__projectTest.sessions, [["session-1", "local_assistant"]]);
  assert.equal(globalThis.__projectTest.approvals[0][0].id, "approval-1");
  assert.equal(controller.destroy(), true);
  assert.equal(controller.destroy(), false);
});

test("schema gate disables every Project write surface", async () => {
  installDocument();
  globalThis.__projectTest = {
    approvals: [], sessions: [], view: [],
    requests: {
      canStageAction() { return true; },
      async fetchSchema() {
        return { ready: false, migration_required: true, target_version: 1 };
      },
    },
  };
  const controller = projects.createProjectsController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), false);
  assert.equal(
    globalThis.__projectTest.view.some(([name, value]) => name === "enabled" && value === false),
    true,
  );
  assert.match(
    globalThis.document.getElementById("projectsStatus").textContent,
    /Dữ liệu Mục tiêu cần được quản trị viên chuẩn bị/u,
  );
  controller.destroy();
});

test("milestone, relation and lifecycle controls keep exact action payloads", async () => {
  const nodes = installDocument();
  const payloads = [];
  globalThis.__projectTest = {
    approvals: [], sessions: [], view: [],
    requests: {
      canStageAction() { return true; },
      async fetchSchema() { return { ready: true }; },
      async fetchPage() {
        return { items: [{ id: 7 }], limit: 25, offset: 0, has_more: false };
      },
      async fetchDetail() {
        return { id: 7, status: "active", milestones: [], todos: [], progress: {} };
      },
      async fetchTodos() { return [{ id: 11, title: "Synthetic", status: "active" }]; },
      async stageAction(payload) {
        payloads.push(payload);
        return { session_id: "session-7", pending_approval: { id: `approval-${payloads.length}` } };
      },
    },
  };
  nodes.get("projectStatusFilter").value = "";
  const controller = projects.createProjectsController({ approvalPort });
  controller.initialize();
  assert.equal(await controller.refresh(), true);

  nodes.get("milestoneTitle").value = "Milestone synthetic";
  nodes.get("milestoneSequence").value = "2";
  nodes.get("milestoneDue").value = "2026-09-01";
  nodes.get("createMilestoneForm").listeners.get("submit")({ preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));
  nodes.get("projectTodoSelect").value = "11";
  nodes.get("projectMilestoneSelect").value = "3";
  nodes.get("linkProjectTodoForm").listeners.get("submit")({ preventDefault() {} });
  await new Promise((resolve) => setTimeout(resolve, 0));
  nodes.get("projectDetail").listeners.get("click")({
    target: { closest: () => ({ dataset: { projectStatus: "paused" } }) },
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  nodes.get("projectDetail").listeners.get("click")({
    target: { closest: () => ({ dataset: {
      milestoneId: "3",
      milestoneStatus: "completed",
    } }) },
  });
  await new Promise((resolve) => setTimeout(resolve, 0));

  assert.deepEqual(payloads, [
    {
      action: "create_project_milestone",
      project_id: 7,
      title: "Milestone synthetic",
      sequence: 2,
      due_at: "2026-09-01",
    },
    {
      action: "link_todo_to_project",
      project_id: 7,
      todo_id: 11,
      milestone_id: 3,
    },
    {
      action: "change_project_status",
      project_id: 7,
      target_status: "paused",
    },
    {
      action: "change_project_milestone_status",
      project_id: 7,
      milestone_id: 3,
      target_status: "completed",
    },
  ]);
  assert.equal(
    globalThis.document.getElementById("projectsStatus").textContent.includes("Bản xem trước"),
    true,
  );
  controller.destroy();
});

test("read-only Projects loads bounded detail without Todo options or POST", async () => {
  const nodes = installDocument();
  const calls = [];
  globalThis.__projectTest = {
    approvals: [], sessions: [], view: [],
    requests: {
      canStageAction() { return false; },
      async fetchSchema() { calls.push("schema"); return { ready: true }; },
      async fetchPage() {
        calls.push("page");
        return { items: [{ id: 9 }], limit: 25, offset: 0, has_more: false };
      },
      async fetchDetail() {
        calls.push("detail");
        return { id: 9, status: "active", milestones: [], todos: [], progress: {} };
      },
      async fetchTodos() { calls.push("todos"); return []; },
      async stageAction() { calls.push("post"); },
    },
  };
  nodes.get("projectStatusFilter").value = "";
  const controller = projects.createProjectsController({ approvalPort, readOnly: true });
  controller.initialize();

  assert.equal(await controller.refresh(), true);
  assert.equal(await controller.stageAction({ action: "create_project" }), false);
  assert.deepEqual(calls, ["schema", "page", "detail"]);
  assert.equal(
    globalThis.__projectTest.view.some(
      ([name, value]) => name === "enabled" && value === false,
    ),
    true,
  );
  assert.deepEqual(
    globalThis.__projectTest.view.find(([name]) => name === "detail").at(-1),
    { allowMutations: false },
  );
  assert.match(nodes.get("projectsStatus").textContent, /chỉ xem/u);
  controller.destroy();
});

test("dashboard wires Projects through the registry without a singleton facade", async () => {
  const [dashboard, app, feature, requests] = await Promise.all([
    readFile(new URL("../../src/interfaces/static/dashboard.html", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/app.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/projects/index.js", import.meta.url), "utf8"),
    readFile(new URL("../../src/interfaces/static/js/features/projects/requests.js", import.meta.url), "utf8"),
  ]);
  assert.match(dashboard, /data-panel="projects"/u);
  assert.match(dashboard, /id="createProjectForm"/u);
  assert.match(dashboard, /id="createProjectDataClass"/u);
  assert.match(dashboard, /id="changeProjectDataClassForm"/u);
  assert.match(rawSource, /action:\s*"change_project_data_class"/u);
  assert.match(dashboard, /id="projectMilestoneList"/u);
  assert.match(dashboard, /id="linkProjectTodoForm"/u);
  assert.match(dashboard, /id="projects"[^>]*data-feature-mount="projects"/u);
  assert.match(app, /createProjectsFeature/u);
  assert.match(app, /featureRegistry\.mount\("projects"\)/u);
  assert.doesNotMatch(app, /\binitializeProjects\(/u);
  assert.match(feature, /mountPoint:\s*"#projects"/u);
  assert.doesNotMatch(rawSource, /export function initializeProjects/u);
  assert.doesNotMatch(rawSource, /from\s+["']\.\/chat\.js["']/u);
  assert.doesNotMatch(rawSource, /method:\s*["'](?:PUT|PATCH|DELETE)["']/u);
  assert.equal((requests.match(/method:\s*"POST"/gu) || []).length, 1);
});

test("failed Project read hides guided empty and never stages an action", async () => {
  installDocument();
  const calls = [];
  globalThis.__projectTest = {
    approvals: [], sessions: [], view: [],
    requests: {
      async fetchSchema() { calls.push("schema"); throw new Error("offline"); },
      async fetchPage() { calls.push("page"); },
      async stageAction() { calls.push("write"); },
    },
  };
  const controller = projects.createProjectsController({ approvalPort });
  controller.initialize();

  assert.equal(await controller.refresh(), false);
  assert.deepEqual(calls, ["schema"]);
  assert.equal(
    globalThis.__projectTest.view.some(([name]) => name === "hide-empty"),
    true,
  );
});
