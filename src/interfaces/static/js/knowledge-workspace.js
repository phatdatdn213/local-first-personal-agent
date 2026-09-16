import { initializeAskMyKnowledge } from "./ask-my-knowledge.js?v=20260916-todo-preview-1";
import { initializeKnowledgeSearch } from "./knowledge-search.js";
import { createKnowledgeWorkspaceView } from "./knowledge-workspace-view.js?v=20260901-ux-refresh-1";
import { initializeResearchLibrary } from "./research-library.js";
import {
  SpecialistExecutionChannel,
  isExecutionChannelAvailable,
} from "./specialist-execution-channel.js";
import { element } from "./ui.js";

let activeWorkspace = null;

export function initializeKnowledgeWorkspace({
  onCommand,
  onFailure,
  onOpenPanel,
  subscribeSpecialistAvailability,
} = {}) {
  if (activeWorkspace) return activeWorkspace;
  const reportFailure = typeof onFailure === "function" ? onFailure : () => {};
  const openPanel = typeof onOpenPanel === "function" ? onOpenPanel : () => false;
  const view = createKnowledgeWorkspaceView();
  const search = initializeKnowledgeSearch({ onFailure: reportFailure });
  const answer = initializeAskMyKnowledge({ onFailure: reportFailure });
  const library = initializeResearchLibrary({
    onCommand,
    onOpenPanel: openPanel,
    onFailure: reportFailure,
  });
  let publicResearchAvailable = false;

  function applySpecialistAvailability(availability) {
    publicResearchAvailable = isExecutionChannelAvailable(
      "public_research",
      SpecialistExecutionChannel.MANUAL,
      availability,
    );
    view.setPublicResearchAvailability({
      manualAvailable: publicResearchAvailable,
    });
  }

  view.initialize();
  view.setPublicResearchAvailability();
  element("researchStartCloudButton").addEventListener("click", () => {
    if (!publicResearchAvailable) return;
    const workflow = element("cloudWorkflow");
    workflow.value = "public_research";
    workflow.dispatchEvent?.(new Event("change", { bubbles: true }));
    if (openPanel("cloud-handoff")) workflow.focus();
  });
  if (typeof subscribeSpecialistAvailability === "function") {
    subscribeSpecialistAvailability(applySpecialistAvailability);
  }

  activeWorkspace = Object.freeze({
    refreshAnswerStatus: answer?.refreshStatus,
    refreshLibrary: library?.refresh,
    runSearch: search?.run,
    showSurface: view.showSurface,
  });
  return activeWorkspace;
}
