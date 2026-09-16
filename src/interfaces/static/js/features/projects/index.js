import { createProjectsController } from "../../projects.js?v=20260916-todo-preview-1";

export function createProjectsFeature({
  approvalPort,
  onFailure = () => {},
} = {}) {
  let controller = null;
  let mountElement = null;

  return Object.freeze({
    id: "projects",
    mountPoint: "#projects",
    initialize(context = {}) {
      mountElement = context.mountElement;
      controller = createProjectsController({ approvalPort, onFailure });
      controller.initialize();
      mountElement.dataset.featureView = "projects";
    },
    refresh(options = {}) {
      if (!controller) throw new Error("Projects feature is not initialized.");
      return controller.refresh(options);
    },
    destroy() {
      controller?.destroy();
      if (mountElement) delete mountElement.dataset.featureView;
      controller = null;
      mountElement = null;
    },
  });
}
