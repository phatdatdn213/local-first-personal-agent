import { createAppearanceController } from "../../appearance.js";
import { createProfilePanelController } from "../../panels.js";
import { createSettingsController } from "../../settings.js?v=20260901-ux-refresh-2";

export function createSettingsFeature({ onFailure, voiceRuntime } = {}) {
  let mountElement = null;
  let appearanceController = null;
  let profileController = null;
  let settingsController = null;
  return Object.freeze({
    id: "profile",
    mountPoint: "#profile",
    initialize(context = {}) {
      mountElement = context.mountElement;
      profileController = createProfilePanelController({ onFailure });
      profileController.initialize({ mountElement });
      appearanceController = createAppearanceController();
      appearanceController.initialize();
      settingsController = createSettingsController({
        appearanceController,
        voiceRuntime,
      });
      settingsController.initialize();
      mountElement.dataset.featureView = "settings";
    },
    refresh(refreshOptions = {}) {
      if (!profileController) {
        throw new Error("settings feature is not initialized.");
      }
      return profileController.refresh(refreshOptions);
    },
    destroy() {
      settingsController?.destroy();
      appearanceController?.destroy();
      profileController?.destroy();
      if (mountElement) delete mountElement.dataset.featureView;
      settingsController = null;
      appearanceController = null;
      profileController = null;
      mountElement = null;
    },
  });
}
