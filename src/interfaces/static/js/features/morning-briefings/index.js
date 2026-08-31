import { createMorningBriefingsController } from "../../morning-briefings.js";

export function createMorningBriefingsFeature(options = {}) {
  let controller = null;
  let mountElement = null;
  return Object.freeze({
    id: "morning-briefings",
    mountPoint: "#morning-briefings",
    initialize(context = {}) {
      mountElement = context.mountElement;
      controller = createMorningBriefingsController(options);
      controller.initialize();
      mountElement.dataset.featureView = "morning-briefings";
    },
    refresh(refreshOptions = {}) {
      if (!controller) {
        throw new Error("Morning Briefings feature is not initialized.");
      }
      return controller.refresh(refreshOptions);
    },
    destroy() {
      controller?.destroy();
      if (mountElement) delete mountElement.dataset.featureView;
      controller = null;
      mountElement = null;
    },
  });
}
