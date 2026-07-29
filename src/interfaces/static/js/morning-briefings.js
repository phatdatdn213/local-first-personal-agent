import { api } from "./api.js";
import { renderMorningBriefings } from "./morning-briefing-view.js";
import { element } from "./ui.js";

let failureHandler = () => {};

export async function fetchMorningBriefings() {
  return api("/morning-briefings?limit=30");
}

export function applyMorningBriefings(
  briefings,
  { silent = false } = {},
) {
  const status = element("morningBriefingStatus");
  const items = Array.isArray(briefings) ? briefings : [];
  element("morningBriefingsList").innerHTML =
    renderMorningBriefings(items);
  if (!silent) {
    status.textContent = items.length
      ? `Đã tải ${items.length} bản tin gần nhất.`
      : "Bản tin đầu tiên sẽ xuất hiện sau lần chạy buổi sáng.";
  }
  return items;
}

export async function loadMorningBriefings({ silent = false } = {}) {
  const status = element("morningBriefingStatus");
  if (!silent) status.textContent = "Đang tải bản tin...";
  try {
    return applyMorningBriefings(await fetchMorningBriefings(), { silent });
  } catch (error) {
    if (!silent) status.textContent = "Không thể tải bản tin sáng.";
    throw error;
  }
}

export function initializeMorningBriefings({ onFailure } = {}) {
  failureHandler = typeof onFailure === "function" ? onFailure : () => {};
  element("refreshMorningBriefingsButton").addEventListener("click", async () => {
    const button = element("refreshMorningBriefingsButton");
    const status = element("morningBriefingStatus");
    if (button.disabled) return;
    button.disabled = true;
    status.setAttribute("aria-busy", "true");
    try {
      await loadMorningBriefings();
    } catch (error) {
      failureHandler(error);
    } finally {
      button.disabled = false;
      status.removeAttribute("aria-busy");
    }
  });
}
