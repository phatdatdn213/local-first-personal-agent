import { fetchMorningBriefingItems } from "./features/morning-briefings/requests.js";
import { renderMorningBriefings } from "./morning-briefing-view.js";
import { createPanelLoader } from "./panel-loader.js";
import { element } from "./ui.js";

function normalizedItems(value) {
  return Array.isArray(value) ? value : [];
}

function setStatus(status, message, kind = "") {
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function createMorningBriefingsController({
  elementById = element,
  onFailure = () => {},
  renderer = renderMorningBriefings,
  request = fetchMorningBriefingItems,
} = {}) {
  let initialized = false;
  let refreshPromise = null;

  function present(value) {
    const items = normalizedItems(value);
    const list = elementById("morningBriefingsList");
    const openSections = new Set(Array.from(
      list.querySelectorAll?.("details[data-briefing-disclosure][open]") || [],
      (node) => node.dataset.briefingDisclosure,
    ));
    list.innerHTML = renderer(items, Date.now(), openSections);
  }

  const loader = createPanelLoader({
    resources: [
      {
        label: "Bản tin sáng",
        name: "briefings",
        present,
        request,
      },
    ],
  });

  async function performRefresh({ background = false } = {}) {
    const status = elementById("morningBriefingStatus");
    if (!background) setStatus(status, "Đang tải bản tin…");
    status.setAttribute("aria-busy", "true");
    try {
      const outcome = await loader.load();
      if (outcome.failures.length) {
        setStatus(
          status,
          "Bản tin sáng chưa cập nhật; dữ liệu cũ vẫn được giữ.",
          "warning",
        );
        for (const failure of outcome.failures) onFailure(failure.error);
      } else {
        const items = normalizedItems(outcome.values.briefings);
        setStatus(
          status,
          items.length
            ? "Đã tải bản tin."
            : "Bản tin đầu tiên sẽ xuất hiện sau lần chạy buổi sáng.",
          "success",
        );
      }
      return outcome;
    } finally {
      status.removeAttribute("aria-busy");
    }
  }

  function refresh(options = {}) {
    if (!initialized) {
      throw new Error("Morning Briefings controller is not initialized.");
    }
    if (refreshPromise) return refreshPromise;
    refreshPromise = performRefresh(options).finally(() => {
      refreshPromise = null;
    });
    return refreshPromise;
  }

  async function handleRefresh() {
    const button = elementById("refreshMorningBriefingsButton");
    if (button.disabled) return;
    button.disabled = true;
    try {
      await refresh();
    } finally {
      button.disabled = false;
    }
  }

  function initialize() {
    if (initialized) return false;
    elementById("refreshMorningBriefingsButton").addEventListener(
      "click",
      handleRefresh,
    );
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    elementById("refreshMorningBriefingsButton").removeEventListener(
      "click",
      handleRefresh,
    );
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize, refresh });
}
