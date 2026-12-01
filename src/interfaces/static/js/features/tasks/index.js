import { createTodosController } from "../../todos.js?v=20260916-todo-preview-1";
import { mountTodoView } from "../../todo-view.js?v=20260915-personal-os-ux-1";

export { fetchTodos } from "./requests.js";

export function createTasksFeature({ approvalPort, onCommand, onOpenCreate, onOpenDeletion } = {}) {
  let controller = null;
  let mountedView = null;

  return Object.freeze({
    id: "tasks",
    mountPoint: "#todos",
    initialize({ mountElement } = {}) {
      mountedView = mountTodoView(mountElement);
      controller = createTodosController({ approvalPort, onCommand, onOpenCreate, onOpenDeletion });
      controller.initialize();
    },
    refresh({ background = false, todos = [] } = {}) {
      if (!controller) throw new Error("Tasks feature is not initialized.");
      return controller.refresh(todos, { background });
    },
    destroy() {
      controller?.destroy();
      mountedView?.destroy();
      controller = null;
      mountedView = null;
    },
  });
}
