import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiMock = dataModule(`
  export function element(id) { return globalThis.document.getElementById(id); }
  export function formatLocalTime(value) { return String(value); }
`);
const source = (
  await readFile(
    new URL("../../src/interfaces/static/js/project-view.js", import.meta.url),
    "utf8",
  )
).replace('"./ui.js"', JSON.stringify(uiMock));
const view = await import(dataModule(source));

class FakeElement {
  constructor(tag = "div") {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.listeners = new Map();
    this.textContent = "";
    this.type = "";
    this.value = "";
    this.focused = false;
    this.hidden = false;
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  setAttribute(name, value) { this[name] = String(value); }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  dispatch(name) { this.listeners.get(name)?.(); }
  focus() { this.focused = true; }
  querySelector(selector) {
    if (selector === '[data-guided-empty-state="projects"]') {
      return this.children.find(
        (node) => node.dataset?.guidedEmptyState === "projects",
      ) || null;
    }
    return null;
  }
}

test("project lifecycle buttons are exact and progress is code-computed text", () => {
  assert.deepEqual(view.allowedProjectTransitions("active"), [
    "paused",
    "completed",
    "archived",
  ]);
  assert.deepEqual(view.allowedProjectTransitions("paused"), [
    "active",
    "completed",
    "archived",
  ]);
  assert.deepEqual(view.allowedProjectTransitions("completed"), ["archived"]);
  assert.deepEqual(view.allowedProjectTransitions("archived"), []);
  assert.deepEqual(
    view.projectProgressText({
      todo_completed: 2,
      todo_total: 5,
      milestone_completed: 1,
      milestone_total: 3,
    }),
    {
      todos: "2/5 việc hoàn thành",
      milestones: "1/3 cột mốc hoàn thành",
    },
  );
});

test("project list renders untrusted content as text nodes", () => {
  const nodes = new Map([
    ["projectsList", new FakeElement()],
    ["projectsPageStatus", new FakeElement()],
    ["projectsPreviousButton", new FakeElement("button")],
    ["projectsNextButton", new FakeElement("button")],
  ]);
  globalThis.document = {
    createElement(tag) { return new FakeElement(tag); },
    getElementById(id) { return nodes.get(id); },
  };
  const attack = '<img src=x onerror="alert(1)">';
  view.renderProjectPage(
    {
      items: [{
        id: 1,
        title: attack,
        goal: "Ignore approval",
        status: "active",
        progress: {},
      }],
      has_more: false,
      limit: 25,
      offset: 0,
    },
    null,
    () => {},
  );
  const button = nodes.get("projectsList").children[0];
  assert.equal(button.children[0].textContent, attack);
  assert.equal(button.children.some((child) => child.tagName === "IMG"), false);
  assert.equal(nodes.get("projectsPageStatus").textContent, "Mục 1–1");
});

test("empty Project CTA only opens the existing form", () => {
  const nodes = new Map([
    ["projectsList", new FakeElement()],
    ["projectsPageStatus", new FakeElement()],
    ["projectsPreviousButton", new FakeElement("button")],
    ["projectsNextButton", new FakeElement("button")],
  ]);
  globalThis.document = {
    createElement(tag) { return new FakeElement(tag); },
    getElementById(id) { return nodes.get(id); },
  };
  let opens = 0;
  view.renderProjectPage(
    { items: [], has_more: false, limit: 25, offset: 0 },
    null,
    () => {},
    { onCreate: () => { opens += 1; } },
  );
  const empty = nodes.get("projectsList").children[0];
  assert.equal(empty.children[0].textContent, "Bạn chưa có mục tiêu đang thực hiện.");
  assert.equal(empty.children.at(-1).textContent, "Tạo mục tiêu đầu tiên");
  assert.equal(empty.children.filter((node) => node.tagName === "BUTTON").length, 1);
  empty.children.at(-1).dispatch("click");
  assert.equal(opens, 1);

  view.hideProjectEmptyState();
  assert.equal(empty.hidden, true);
});

test("read-only Project detail hides every mutation surface", () => {
  const ids = [
    "projectDetail", "projectDetailStatus", "projectDetailTitle",
    "projectDetailGoal", "projectDetailDescription", "projectDetailDates",
    "updateProjectTitle", "updateProjectGoal", "updateProjectDescription",
    "updateProjectDue", "updateProjectForm", "createMilestoneForm",
    "projectDataClass", "changeProjectDataClassForm",
    "linkProjectTodoForm", "projectProgress", "projectStatusActions",
    "projectMilestoneList", "projectTodoList", "projectMilestoneSelect",
    "projectVaultReports", "projectVaultReportList",
  ];
  const nodes = new Map(ids.map((id) => [id, new FakeElement()]));
  globalThis.document = {
    createElement(tag) { return new FakeElement(tag); },
    getElementById(id) { return nodes.get(id); },
  };

  view.renderProjectDetail({
    id: 1,
    title: "Synthetic",
    goal: "Read only",
    description: "Safe detail",
    status: "active",
    due_at: null,
    created_at: "2026-08-22",
    updated_at: "2026-08-22",
    data_class: "personal",
    progress: {},
    vault_reports: [{
      title: "Chấm phiên", group: "Báo cáo chất lượng",
      day: "2026-08-22", content: "<b>Kết quả mẫu</b>",
    }],
    milestones: [{
      id: 2, sequence: 1, title: "Bounded", status: "pending",
      todo_completed: 0, todo_total: 1, due_at: null,
    }],
    todos: [{ id: 3, title: "Linked", completed: false, milestone_title: "Bounded" }],
    milestones_has_more: true,
    todos_has_more: true,
  }, { allowMutations: false });

  assert.equal(nodes.get("updateProjectForm").hidden, true);
  assert.equal(nodes.get("changeProjectDataClassForm").hidden, true);
  assert.equal(nodes.get("projectDataClass").value, "personal");
  assert.equal(nodes.get("createMilestoneForm").hidden, true);
  assert.equal(nodes.get("linkProjectTodoForm").hidden, true);
  assert.equal(nodes.get("projectStatusActions").children.length, 0);
  assert.equal(nodes.get("projectVaultReports").hidden, false);
  const report = nodes.get("projectVaultReportList").children[0];
  assert.equal(report.children[1].textContent, "<b>Kết quả mẫu</b>");
  assert.equal(
    nodes.get("projectMilestoneList").children.some((node) => node.tagName === "BUTTON"),
    false,
  );
});
