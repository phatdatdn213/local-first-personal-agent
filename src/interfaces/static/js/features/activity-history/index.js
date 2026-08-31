import { createActivityHistoryController } from "../../activity-history.js?v=20260829-phase23-daily-work-4";

export function createActivityHistoryFeature({
  approvalPort,
  onFailure = () => {},
} = {}) {
  let controller = null;
  let mountElement = null;

  return Object.freeze({
    id: "activity-history",
    mountPoint: "#activityHistory",
    initialize(context = {}) {
      mountElement = context.mountElement;
      controller = createActivityHistoryController({ approvalPort, onFailure });
      controller.initialize();
      mountElement.dataset.featureView = "activity-history";
    },
    refresh(options = {}) {
      if (!controller) {
        throw new Error("Activity History feature is not initialized.");
      }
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
