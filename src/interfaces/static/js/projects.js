import {
  fetchProjectDetail,
  fetchProjectPage,
  fetchProjectSchema,
  fetchProjectTodos,
  stageProjectAction,
} from "./features/projects/requests.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260831-phase26-release-1";
import {
  hideProjectEmptyState,
  hideProjectDetail,
  renderProjectDetail,
  renderProjectPage,
  renderProjectTodoOptions,
  setProjectsEnabled,
} from "./project-view.js";
import { rememberActiveSession } from "./session.js";
import { element } from "./ui.js";

const PAGE_SIZE = 25;
const DEFAULT_REQUESTS = Object.freeze({
  fetchDetail: fetchProjectDetail,
  fetchPage: fetchProjectPage,
  fetchSchema: fetchProjectSchema,
  fetchTodos: fetchProjectTodos,
  stageAction: stageProjectAction,
});

function optionalValue(id) {
  const value = String(element(id).value || "").trim();
  return value || null;
}

function positiveValue(id) {
  const value = Number(element(id).value);
  return Number.isInteger(value) && value > 0 ? value : null;
}

export function createProjectsController({
  approvalPort,
  onFailure = () => {},
  readOnly = !dashboardRequestAllowed("/projects/actions", { method: "POST" }),
  requests = DEFAULT_REQUESTS,
} = {}) {
  if (typeof approvalPort?.render !== "function") {
    throw new TypeError("Projects cần platform approval port.");
  }
  let selectedProjectId = null;
  let currentProject = null;
  let offset = 0;
  let hasMore = false;
  let loading = false;
  let initialized = false;
  const cleanupCallbacks = [];
  const mutationsAllowed = !readOnly;

  function setStatus(message, kind = "") {
    const status = element("projectsStatus");
    status.textContent = String(message || "");
    status.dataset.kind = kind;
  }

  function listen(target, eventName, callback) {
    target.addEventListener(eventName, callback);
    cleanupCallbacks.push(() => target.removeEventListener(eventName, callback));
  }

  async function stageAction(payload) {
    if (!initialized || loading) return false;
    if (!mutationsAllowed) {
      setStatus("Chế độ chỉ xem.", "warning");
      return false;
    }
    loading = true;
    setStatus("Đang chuẩn bị bản xem trước; chưa có dữ liệu nào bị thay đổi…");
    try {
      const data = await requests.stageAction(payload);
      rememberActiveSession(data.session_id, "local_assistant");
      approvalPort.render([data.pending_approval]);
      setStatus(
        "Bản xem trước đã vào mục Hành động. Dữ liệu chỉ đổi nếu bạn cho phép.",
        "success",
      );
      return true;
    } catch (error) {
      setStatus(`Không thể tạo đề xuất mục tiêu: ${error.message}`, "error");
      onFailure(error);
      return false;
    } finally {
      loading = false;
    }
  }

  async function loadDetail(projectId) {
    if (!Number.isInteger(projectId) || projectId <= 0) return false;
    try {
      const project = await requests.fetchDetail(projectId);
      const mutable = mutationsAllowed;
      const todos = mutable ? await requests.fetchTodos() : [];
      selectedProjectId = projectId;
      currentProject = project;
      renderProjectDetail(project, { allowMutations: mutable });
      if (mutable) renderProjectTodoOptions(todos);
      return true;
    } catch (error) {
      setStatus(`Không thể tải chi tiết mục tiêu: ${error.message}`, "error");
      onFailure(error);
      return false;
    }
  }

  async function refresh({ background = false } = {}) {
    if (!initialized) throw new Error("Projects controller is not initialized.");
    if (loading && background) return false;
    try {
      const schema = await requests.fetchSchema();
      if (!schema.ready) {
        hideProjectEmptyState();
        currentProject = null;
        selectedProjectId = null;
        hideProjectDetail();
        setProjectsEnabled(false);
        element("projectsList").textContent = "Dữ liệu Mục tiêu chưa sẵn sàng.";
        setStatus(
          "Dữ liệu Mục tiêu cần được quản trị viên chuẩn bị trước khi sử dụng.",
          "warning",
        );
        return false;
      }
      setProjectsEnabled(mutationsAllowed);
      const statusFilter = element("projectStatusFilter").value;
      const page = await requests.fetchPage({
        limit: PAGE_SIZE,
        offset,
        status: statusFilter,
      });
      const pagination = renderProjectPage(
        page,
        selectedProjectId,
        (projectId) => {
          void loadDetail(projectId);
        },
        {
          guidedEmpty: statusFilter === "" || statusFilter === "active",
          onCreate: () => {
            element("createProjectComposer").open = true;
            element("createProjectTitle").focus();
          },
        },
      );
      hasMore = pagination.hasMore;
      const ids = page.items.map((item) => item.id);
      if (selectedProjectId && ids.includes(selectedProjectId)) {
        await loadDetail(selectedProjectId);
      } else if (page.items.length) {
        await loadDetail(page.items[0].id);
      } else {
        selectedProjectId = null;
        currentProject = null;
        hideProjectDetail();
      }
      setStatus(
        mutationsAllowed
          ? "Dữ liệu Mục tiêu trên máy đã được tải."
          : "Đã tải Mục tiêu ở chế độ chỉ xem.",
        "success",
      );
      return true;
    } catch (error) {
      hideProjectEmptyState();
      setStatus(`Không thể tải Mục tiêu và tiến độ: ${error.message}`, "error");
      onFailure(error);
      return false;
    }
  }

  function handleCreateProject(event) {
    event.preventDefault();
    void stageAction({
      action: "create_project",
      title: element("createProjectTitle").value,
      goal: element("createProjectGoal").value,
      description: element("createProjectDescription").value,
      due_at: optionalValue("createProjectDue"),
      data_class: element("createProjectDataClass").value,
    });
  }

  function handleUpdateProject(event) {
    event.preventDefault();
    if (!selectedProjectId) return;
    void stageAction({
      action: "update_project",
      project_id: selectedProjectId,
      title: element("updateProjectTitle").value,
      goal: element("updateProjectGoal").value,
      description: element("updateProjectDescription").value,
      due_at: optionalValue("updateProjectDue"),
    });
  }

  function handleChangeDataClass(event) {
    event.preventDefault();
    if (!selectedProjectId) return;
    void stageAction({
      action: "change_project_data_class",
      project_id: selectedProjectId,
      data_class: element("projectDataClass").value,
    });
  }

  function handleCreateMilestone(event) {
    event.preventDefault();
    const sequence = positiveValue("milestoneSequence");
    if (!selectedProjectId || sequence === null) {
      setStatus("Thứ tự milestone phải là số nguyên dương.", "error");
      return;
    }
    void stageAction({
      action: "create_project_milestone",
      project_id: selectedProjectId,
      title: element("milestoneTitle").value,
      sequence,
      due_at: optionalValue("milestoneDue"),
    });
  }

  function handleLinkTodo(event) {
    event.preventDefault();
    const todoId = positiveValue("projectTodoSelect");
    if (!selectedProjectId || todoId === null) {
      setStatus("Hãy chọn một việc hiện có.", "error");
      return;
    }
    void stageAction({
      action: "link_todo_to_project",
      project_id: selectedProjectId,
      todo_id: todoId,
      milestone_id: positiveValue("projectMilestoneSelect"),
    });
  }

  function handleDetailClick(event) {
    const button = event.target?.closest?.("button");
    if (!button || !selectedProjectId) return;
    if (button.dataset.projectStatus) {
      void stageAction({
        action: "change_project_status",
        project_id: selectedProjectId,
        target_status: button.dataset.projectStatus,
      });
      return;
    }
    if (!button.dataset.milestoneStatus) return;
    const milestoneId = Number(button.dataset.milestoneId);
    if (!Number.isInteger(milestoneId) || milestoneId <= 0) return;
    void stageAction({
      action: "change_project_milestone_status",
      project_id: selectedProjectId,
      milestone_id: milestoneId,
      target_status: button.dataset.milestoneStatus,
    });
  }

  function initialize() {
    if (initialized) return false;
    listen(element("createProjectForm"), "submit", handleCreateProject);
    listen(element("updateProjectForm"), "submit", handleUpdateProject);
    listen(element("changeProjectDataClassForm"), "submit", handleChangeDataClass);
    listen(element("createMilestoneForm"), "submit", handleCreateMilestone);
    listen(element("linkProjectTodoForm"), "submit", handleLinkTodo);
    listen(element("projectDetail"), "click", handleDetailClick);
    listen(element("refreshProjectsButton"), "click", () => void refresh());
    listen(element("projectStatusFilter"), "change", () => {
      offset = 0;
      void refresh();
    });
    listen(element("projectsPreviousButton"), "click", () => {
      offset = Math.max(0, offset - PAGE_SIZE);
      void refresh();
    });
    listen(element("projectsNextButton"), "click", () => {
      if (!hasMore) return;
      offset += PAGE_SIZE;
      void refresh();
    });
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    while (cleanupCallbacks.length) cleanupCallbacks.pop()();
    selectedProjectId = null;
    currentProject = null;
    offset = 0;
    hasMore = false;
    loading = false;
    initialized = false;
    return true;
  }

  return Object.freeze({
    destroy,
    initialize,
    refresh,
    selectedProject() {
      return currentProject;
    },
    stageAction,
  });
}
