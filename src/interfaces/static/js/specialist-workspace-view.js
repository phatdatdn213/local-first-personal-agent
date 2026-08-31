import { normalizeSpecialistAvailability } from "./specialist-execution-channel.js";
import { element } from "./ui.js";

const CHANNEL_STATUS = Object.freeze({
  local: Object.freeze({
    elementId: "localLlmStatus",
    ready: "Sẵn sàng",
    unavailable: "Chưa sẵn sàng",
  }),
  manual: Object.freeze({
    elementId: "manualCloudStatus",
    ready: "Sẵn sàng",
    unavailable: "Chưa sẵn sàng",
  }),
  cloud: Object.freeze({
    elementId: "apiCloudStatus",
    ready: "Sẵn sàng",
    unavailable: "Đã tắt",
  }),
});

function setChannelStatus(channel, available) {
  const presentation = CHANNEL_STATUS[channel];
  const status = element(presentation.elementId);
  status.textContent = available
    ? presentation.ready
    : presentation.unavailable;
  status.dataset.available = String(available);
}

export function setSpecialistWorkspaceStatus(message, kind = "info") {
  const status = element("specialistWorkspaceStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function setSpecialistStatusRefreshPending(value) {
  element("refreshCloudStatusButton").disabled = value === true;
}

export function applySpecialistWorkspaceAvailability(value) {
  const availability = normalizeSpecialistAvailability(value);
  setChannelStatus("local", availability.localAvailable);
  setChannelStatus("manual", availability.manualAvailable);
  setChannelStatus("cloud", availability.apiAvailable);
  setSpecialistWorkspaceStatus(
    value?.message || "Không thể xác định trạng thái Orchestrator.",
    value?.available === false ? "error" : "info",
  );
  return availability;
}

export const specialistWorkspaceChannels = Object.freeze([
  "local",
  "manual",
  "cloud",
]);
