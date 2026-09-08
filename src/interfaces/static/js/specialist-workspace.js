import { api } from "./api.js";
import { dashboardRequestAllowed } from "./access-capabilities.js?v=20260831-phase26-release-1";
import { initializeHandoffReviewCenter } from "./handoff-review-center.js?v=20260901-ux-refresh-1";
import { emptySpecialistAvailability } from "./specialist-execution-channel.js";
import {
  applySpecialistWorkspaceAvailability,
  setSpecialistStatusRefreshPending,
  setSpecialistWorkspaceStatus,
} from "./specialist-workspace-view.js?v=20260901-ux-refresh-1";
import { element } from "./ui.js";

export function createSpecialistWorkspaceCoordinator({
  initializeReviewCenter = initializeHandoffReviewCenter,
  onAvailability,
  onFailure,
  restoreSession,
} = {}) {
  const publishAvailability =
    typeof onAvailability === "function" ? onAvailability : () => {};
  const reportFailure = typeof onFailure === "function" ? onFailure : () => {};
  const restore =
    typeof restoreSession === "function" ? restoreSession : async () => {};
  let availability = emptySpecialistAvailability;
  let initialized = false;
  let reviewCenter = null;
  let refreshPromise = null;
  const availabilitySubscribers = new Set();

  if (typeof initializeReviewCenter !== "function") {
    throw new TypeError("Specialist Workspace thiếu Review Center.");
  }

  function publishCurrentAvailability() {
    publishAvailability(availability);
    for (const subscriber of availabilitySubscribers) subscriber(availability);
  }

  function subscribeAvailability(subscriber) {
    if (typeof subscriber !== "function") {
      throw new TypeError("Subscriber trạng thái specialist không hợp lệ.");
    }
    availabilitySubscribers.add(subscriber);
    subscriber(availability);
    return () => availabilitySubscribers.delete(subscriber);
  }

  function refreshStatus() {
    if (refreshPromise) return refreshPromise;
    refreshPromise = (async () => {
      setSpecialistStatusRefreshPending(true);
      try {
        const status = await api("/orchestrator/cloud/status");
        const projectedStatus = dashboardRequestAllowed(
          "/orchestrator/cloud/handoffs", { method: "POST" },
        )
          ? status
          : {
              ...status,
              api_available: false,
              local_available: false,
              local_workflows: [],
              manual_available: false,
              message: "Trợ lý trên máy chỉ đọc; tạo yêu cầu bị khóa.",
            };
        availability = applySpecialistWorkspaceAvailability(projectedStatus);
        publishCurrentAvailability();
        return status;
      } catch (error) {
        const message =
          "Không thể kiểm tra bộ điều phối trên máy. Dữ liệu không bị thay đổi; hãy tải lại sau.";
        availability = applySpecialistWorkspaceAvailability({
          api_available: false,
          available: false,
          local_available: false,
          local_workflows: [],
          manual_available: false,
          message,
        });
        publishCurrentAvailability();
        setSpecialistWorkspaceStatus(message, "error");
        reportFailure(error);
        throw error;
      } finally {
        setSpecialistStatusRefreshPending(false);
        refreshPromise = null;
      }
    })();
    return refreshPromise;
  }

  function initialize() {
    if (initialized) return false;
    initialized = true;
    reviewCenter = initializeReviewCenter({ onFailure: reportFailure });
    element("refreshCloudStatusButton").addEventListener("click", () => {
      void refreshStatus().catch(() => {});
    });
    void refreshStatus().then(restore).catch(() => {});
    return true;
  }

  async function refresh() {
    const status = await refreshStatus();
    await reviewCenter?.refresh();
    return status;
  }

  return Object.freeze({
    availability: () => availability,
    initialize,
    refresh,
    refreshStatus,
    subscribeAvailability,
  });
}
