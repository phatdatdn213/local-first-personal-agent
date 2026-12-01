import {
  checkTodoReminders,
  destroyTodoReminders,
  initializeTodoReminders,
  setTodoReminder,
} from "./todo-reminders.js?v=20260901-ux-refresh-1";
import {
  listActiveTodoOptions,
  replaceTodoCatalog,
} from "./todo-catalog.js";
import { resourceCommand } from "./resource-actions.js";
import { hasDirtyOrFocusedInput } from "./refresh-guard.js";
import { TODO_VIEW_IDS, renderTodos, selectTodoFilter } from "./todo-view.js?v=20260915-personal-os-ux-1";
import { element } from "./ui.js";
import {
  fetchTodos,
  stageTodoProposal,
} from "./features/tasks/requests.js";
import {
  currentAccessCapabilities,
  dashboardRequestAllowed,
} from "./access-capabilities.js?v=20260916-todo-preview-1";
import { rememberActiveSession } from "./session.js";

export { fetchTodos };

export function hasTodoDraft(
  container = element("todos-list"),
  activeElement = document.activeElement,
) {
  return hasDirtyOrFocusedInput(container, {
    activeElement,
    selector: "input, textarea",
  });
}

export function applyTodos(todos, { background = false } = {}) {
  replaceTodoCatalog(todos);
  const preservedDraft = background && hasTodoDraft();
  const capabilities = currentAccessCapabilities();
  const remoteCreate =
    capabilities?.remoteWriteCapabilities?.todoCreate === true ||
    capabilities?.profile === "tailnet_todo_write";
  const remoteMutations = ["todoEdit", "todoComplete", "todoArchive", "todoRestore"]
    .some((name) => capabilities?.remoteWriteCapabilities?.[name] === true);
  const chatMutations = dashboardRequestAllowed("/chat", { method: "POST" });
  if (!preservedDraft) {
    const renderOptions = {
      allowCreate: remoteCreate || chatMutations,
      allowMutations: remoteMutations || chatMutations,
    };
    if (remoteMutations) renderOptions.remoteMutations = true;
    if (capabilities && dashboardRequestAllowed("/data-deletion") &&
        dashboardRequestAllowed("/data-deletion", { method: "POST" })) {
      renderOptions.allowDeleteManagement = true;
    }
    renderTodos(todos, renderOptions);
  }
  checkTodoReminders(todos);
  return {
    options: listActiveTodoOptions(),
    preservedDraft,
    todos,
  };
}

export function createTodosController({
  approvalPort,
  onCommand,
  onOpenCreate,
  onOpenDeletion = () => {},
  stageProposal = stageTodoProposal,
} = {}) {
  const queueCommand =
    typeof onCommand === "function" ? onCommand : async () => {};
  const openCreate =
    typeof onOpenCreate === "function" ? onOpenCreate : () => false;
  let initialized = false;
  let todoList = null;
  let createForm = null;

  function remoteCreateEnabled() {
    return (
      (currentAccessCapabilities()?.remoteWriteCapabilities?.todoCreate === true ||
        currentAccessCapabilities()?.profile === "tailnet_todo_write") &&
      dashboardRequestAllowed("/todos/proposals", { method: "POST" })
    );
  }

  async function handleRemoteCreate(event) {
    event.preventDefault();
    if (!remoteCreateEnabled()) return false;
    const status = element(TODO_VIEW_IDS.createStatus);
    const submit = createForm.querySelector('button[type="submit"]');
    submit.disabled = true;
    status.textContent = "Đang chuẩn bị bản xem trước; chưa ghi dữ liệu…";
    try {
      const dueAt = element(TODO_VIEW_IDS.createDue).value.trim();
      const data = await stageProposal({
        title: element(TODO_VIEW_IDS.createTitle).value,
        description: element(TODO_VIEW_IDS.createDescription).value,
        due_at: dueAt || null,
      });
      rememberActiveSession(data.session_id, "local_assistant");
      approvalPort.captureSource("todos", submit);
      approvalPort.render([data.pending_approval]);
      approvalPort.trackStatus?.(data.pending_approval.id, status);
      status.textContent =
        "Bản xem trước đã vào mục Hành động. Chưa có dữ liệu nào bị thay đổi.";
      return true;
    } catch (error) {
      status.textContent = `Không thể tạo bản xem trước: ${error.message}`;
      return false;
    } finally {
      submit.disabled = false;
    }
  }

  async function handleTodoClick(event) {
    const button = event.target?.closest?.("button");
    if (!button || button.disabled) return;
    if (button.dataset.todoFilterChoice) {
      selectTodoFilter(todoList, button.dataset.todoFilterChoice);
      return;
    }
    if (button.dataset.openTodoDeletion !== undefined) {
      onOpenDeletion();
      return;
    }
    if (button.dataset.todoCreate !== undefined || button.dataset.todoEmptyAction === "create") {
      if (remoteCreateEnabled()) {
        element(TODO_VIEW_IDS.createTitle).focus();
      } else {
        openCreate();
      }
      return;
    }
    if (button.dataset.todoAction) {
      const capabilities = currentAccessCapabilities();
      const remoteActionMap = {
        update_todo: "todoEdit",
        complete_todo: "todoComplete",
        archive_todo: "todoArchive",
        restore_todo: "todoRestore",
      };
      const remoteCapability = remoteActionMap[button.dataset.todoAction];
      if (
        remoteCapability &&
        capabilities?.remoteWriteCapabilities?.[remoteCapability] === true &&
        dashboardRequestAllowed("/todos/proposals", { method: "POST" })
      ) {
        button.disabled = true;
        const status = element(TODO_VIEW_IDS.createStatus);
        status.textContent = "Đang chuẩn bị bản xem trước; chưa ghi dữ liệu…";
        try {
          const todoId = Number(button.dataset.todoId);
          const payload = { action: button.dataset.todoAction, todo_id: todoId };
          if (button.dataset.todoAction === "update_todo") {
            const card = button.closest("[data-todo-status]");
            payload.title = card.querySelector('[data-todo-edit="title"]').value;
            payload.description = card.querySelector('[data-todo-edit="description"]').value;
            payload.due_at = card.querySelector('[data-todo-edit="due_at"]').value || null;
          }
          const data = await stageProposal(payload);
          rememberActiveSession(data.session_id, "local_assistant");
          approvalPort.captureSource("todos", button);
          approvalPort.render([data.pending_approval]);
          approvalPort.trackStatus?.(data.pending_approval.id, status);
          status.textContent = "Bản xem trước đã vào mục Hành động. Chưa có dữ liệu nào bị thay đổi.";
        } catch (error) {
          status.textContent = `Không thể nhận bản xem trước: ${error.message}. Kiểm tra mục Hành động trước khi gửi lại.`;
        } finally {
          button.disabled = false;
        }
        return;
      }
      const command = resourceCommand(
        button.dataset.todoAction,
        button.dataset.todoId,
      );
      if (command) await queueCommand(command);
      return;
    }
    if (button.dataset.setTodoReminder) {
      await setTodoReminder(Number(button.dataset.setTodoReminder));
    }
  }

  function handleClick(event) {
    void handleTodoClick(event);
  }

  function initialize() {
    if (initialized) return false;
    initializeTodoReminders({ onCommand: queueCommand });
    todoList = element("todos-list");
    createForm = element(TODO_VIEW_IDS.createForm);
    createForm.hidden = !remoteCreateEnabled();
    todoList.addEventListener("click", handleClick);
    createForm.addEventListener("submit", handleRemoteCreate);
    initialized = true;
    return true;
  }

  function refresh(todos, options = {}) {
    if (!initialized) throw new Error("Tasks controller is not initialized.");
    createForm.hidden = !remoteCreateEnabled();
    return applyTodos(todos, options);
  }

  function destroy() {
    if (!initialized) return false;
    todoList?.removeEventListener("click", handleClick);
    createForm?.removeEventListener("submit", handleRemoteCreate);
    destroyTodoReminders();
    todoList = null;
    createForm = null;
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize, refresh });
}
