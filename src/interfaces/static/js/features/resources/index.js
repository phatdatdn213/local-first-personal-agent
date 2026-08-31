import {
  createCalendarPanelController,
  createMemoriesPanelController,
  createNotesPanelController,
  createProfilePanelController,
} from "../../panels.js?v=20260829-phase23-daily-work-3";

function createResourceFeature({
  controllerFactory,
  featureId,
  mountPoint,
  options,
}) {
  let controller = null;
  let mountElement = null;
  return Object.freeze({
    id: featureId,
    mountPoint,
    initialize(context = {}) {
      mountElement = context.mountElement;
      controller = controllerFactory(options);
      controller.initialize({ mountElement });
      mountElement.dataset.featureView = featureId;
    },
    refresh(refreshOptions = {}) {
      if (!controller) {
        throw new Error(`${featureId} feature is not initialized.`);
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

export function createCalendarFeature(options = {}) {
  return createResourceFeature({
    controllerFactory: createCalendarPanelController,
    featureId: "calendar",
    mountPoint: "#calendar",
    options,
  });
}

export function createMemoriesFeature(options = {}) {
  return createResourceFeature({
    controllerFactory: createMemoriesPanelController,
    featureId: "memories",
    mountPoint: "#memories",
    options,
  });
}

export function createNotesFeature(options = {}) {
  return createResourceFeature({
    controllerFactory: createNotesPanelController,
    featureId: "notes",
    mountPoint: "#notes",
    options,
  });
}

export function createProfileFeature(options = {}) {
  return createResourceFeature({
    controllerFactory: createProfilePanelController,
    featureId: "profile",
    mountPoint: "#profile",
    options,
  });
}
