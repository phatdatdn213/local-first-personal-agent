import { createTodosController } from "../../todos.js";
import { mountTodoView } from "../../todo-view.js";

export { fetchTodos } from "./requests.js";

export function createTasksFeature({ approvalPort, onCommand, onOpenCreate } = {}) {
  let controller = null;
  let mountedView = null;

  return Object.freeze({
    id: "tasks",
    mountPoint: "#todos",
    initialize({ mountElement } = {}) {
      mountedView = mountTodoView(mountElement);
      controller = createTodosController({ approvalPort, onCommand, onOpenCreate });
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
