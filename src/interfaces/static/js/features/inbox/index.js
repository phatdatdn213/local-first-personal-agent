import { createInboxController } from "../../inbox.js?v=20260901-ux-refresh-3";
import { mountInboxView } from "../../inbox-view.js?v=20260901-ux-refresh-1";

export function createInboxFeature({
  approvalPort,
  onFailure = () => {},
} = {}) {
  let controller = null;
  let mountedView = null;

  return Object.freeze({
    id: "inbox",
    mountPoint: "#inbox",
    initialize({ mountElement } = {}) {
      mountedView = mountInboxView(mountElement);
      controller = createInboxController({ approvalPort, onFailure });
      controller.initialize();
    },
    refresh(options = {}) {
      if (!controller) throw new Error("Inbox feature is not initialized.");
      return controller.refresh(options);
    },
    destroy() {
      controller?.destroy();
      mountedView?.destroy();
      controller = null;
      mountedView = null;
    },
  });
}
