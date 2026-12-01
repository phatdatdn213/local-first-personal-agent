const SURFACES = Object.freeze({
  answer: "askKnowledgeSurface",
  library: "research-library",
  public_research: "publicResearchSurface",
  search: "knowledgeSearchSurface",
});

export function createKnowledgeWorkspaceView({ documentRef = document } = {}) {
  let activeSurface = "search";
  let initialized = false;

  function showSurface(value) {
    const surface = Object.hasOwn(SURFACES, value) ? value : "search";
    activeSurface = surface;
    for (const button of documentRef.querySelectorAll(
      "[data-knowledge-workspace-tab]",
    )) {
      const active = button.dataset.knowledgeWorkspaceTab === surface;
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
    }
    for (const [name, id] of Object.entries(SURFACES)) {
      const section = documentRef.getElementById(id);
      section.hidden = name !== surface;
    }
    return surface;
  }

  function initialize() {
    if (initialized) return false;
    initialized = true;
    const tabs = Array.from(documentRef.querySelectorAll(
      "[data-knowledge-workspace-tab]",
    ));
    for (const [index, button] of tabs.entries()) {
      button.addEventListener("click", () => {
        showSurface(button.dataset.knowledgeWorkspaceTab);
      });
      button.addEventListener("keydown", (event) => {
        const next = {
          ArrowLeft: (index + tabs.length - 1) % tabs.length,
          ArrowRight: (index + 1) % tabs.length,
          Home: 0,
          End: tabs.length - 1,
        }[event.key];
        if (!Number.isInteger(next)) return;
        event.preventDefault();
        const tab = tabs[next];
        showSurface(tab.dataset.knowledgeWorkspaceTab);
        tab.focus();
      });
    }
    showSurface(activeSurface);
    return true;
  }

  function setPublicResearchAvailability({ manualAvailable = false } = {}) {
    const button = documentRef.getElementById("researchStartCloudButton");
    const status = documentRef.getElementById("publicResearchCapabilityStatus");
    button.disabled = manualAvailable !== true;
    button.dataset.manualAvailable = String(manualAvailable === true);
    button.dataset.cloudAvailable = "false";
    status.dataset.kind = manualAvailable === true ? "info" : "warning";
    status.textContent = manualAvailable === true
      ? "Tra cứu nguồn công khai chỉ sẵn sàng ở chế độ bạn tự chuyển nội dung. Dịch vụ bên ngoài vẫn bị tắt."
      : "Tra cứu nguồn công khai chưa sẵn sàng. Dịch vụ bên ngoài vẫn bị tắt.";
  }

  return Object.freeze({
    activeSurface: () => activeSurface,
    initialize,
    setPublicResearchAvailability,
    showSurface,
  });
}
