import { createTodayCockpitController } from "./controller.js";

export function createTodayFeature(options = {}) {
  const controller = createTodayCockpitController(options);
  const onOpenPanel = options.onOpenPanel;
  return Object.freeze({
    destroy() {
      return controller.destroy();
    },
    id: "today",
    initialize({ mountElement } = {}) {
      return controller.initialize({ mountElement, onOpenPanel });
    },
    mountPoint: "#today",
    refresh(payload = {}) {
      return controller.refresh(payload);
    },
  });
}
