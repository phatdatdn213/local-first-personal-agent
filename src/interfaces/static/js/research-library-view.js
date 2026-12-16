import { element } from "./ui.js";
import {
  createSafeTextNode,
  renderSafeSourceList,
} from "./knowledge-source-view.js";

function documentRef() {
  return element("researchList").ownerDocument || document;
}

function textNode(tagName, text, className = "") {
  return createSafeTextNode(element("researchList"), tagName, text, className);
}

function displayId(value) {
  const normalized = Number(value);
  return Number.isSafeInteger(normalized) && normalized !== 0 ? normalized : null;
}

export function setResearchStatus(message, kind = "info") {
  const status = element("researchStatus");
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function setResearchBusy(value) {
  element("researchList").setAttribute("aria-busy", String(value === true));
  element("researchRefreshButton").disabled = value === true;
  element("researchSearchButton").disabled = value === true;
}

export function renderResearchList(items, selectedId = null) {
  const container = element("researchList");
  container.replaceChildren();
  const collection = Array.isArray(items) ? items : [];
  for (const note of collection) {
    const noteId = displayId(note?.id);
    if (noteId === null) continue;
    const card = documentRef().createElement("article");
    card.className = "card research-note-card";

    const openButton = textNode(
      "button",
      note?.title || "(Nghiên cứu chưa có tiêu đề)",
      "research-note-title",
    );
    openButton.type = "button";
    openButton.dataset.researchNoteId = String(noteId);
    openButton.setAttribute("aria-controls", "researchDetailCard");
    if (noteId === selectedId) openButton.setAttribute("aria-current", "true");
    card.appendChild(openButton);

    const tags = Array.isArray(note?.tags)
      ? note.tags.filter((tag) => typeof tag === "string")
      : [];
    const metadata = [
      tags.map((tag) => `#${tag}`).join(" "),
      String(note?.updated_at || note?.created_at || "").slice(0, 10),
    ].filter(Boolean);
    if (metadata.length) {
      card.appendChild(textNode("p", metadata.join(" · "), "meta"));
    }

    if (note?.read_only !== true && noteId > 0) {
      const actions = documentRef().createElement("div");
      actions.className = "resource-actions";
      const deleteButton = textNode(
        "button",
        "Yêu cầu xóa",
        "button button-secondary button-danger",
      );
      deleteButton.type = "button";
      deleteButton.dataset.researchDeleteId = String(noteId);
      actions.appendChild(deleteButton);
      card.appendChild(actions);
    }
    container.appendChild(card);
  }
  if (!container.children.length) {
    container.appendChild(
      textNode("div", "Chưa có ghi chú nghiên cứu phù hợp.", "empty"),
    );
  }
  return collection.length;
}

export function renderResearchDetail(value) {
  const card = element("researchDetailCard");
  element("researchDetailTitle").textContent = String(
    value?.title || "Nghiên cứu",
  );
  const tags = Array.isArray(value?.tags)
    ? value.tags.filter((tag) => typeof tag === "string")
    : [];
  element("researchDetailMeta").textContent = [
    tags.map((tag) => `#${tag}`).join(" "),
    String(value?.updated_at || value?.created_at || "").slice(0, 10),
  ]
    .filter(Boolean)
    .join(" · ");
  element("researchDetailContent").textContent = String(value?.content || "");

  const sources = element("researchDetailSources");
  const sourceValues = Array.isArray(value?.sources)
    ? value.sources.filter((source) => typeof source === "string")
    : [];
  renderSafeSourceList(sources, sourceValues);
  element("researchSourcesSection").hidden = sourceValues.length === 0;
  card.hidden = false;
  element("researchDetailTitle").focus();
}

export function closeResearchDetail() {
  element("researchDetailCard").hidden = true;
  element("researchDetailContent").textContent = "";
  element("researchDetailSources").replaceChildren();
}
