import { element } from "./ui.js";
import {
  appendSafeSourceCard,
  boundSourceReferences,
  createSafeTextNode,
  indexedLocalSources,
} from "./knowledge-source-view.js";

export function setAskKnowledgeEnabled(enabled) {
  const value = enabled === true;
  element("askKnowledgeButton").disabled = !value;
  element("askKnowledgeQuestion").disabled = !value;
  element("askKnowledgeMode").disabled = !value;
}

export function setAskKnowledgeBusy(busy) {
  const value = busy === true;
  element("askKnowledgeResult").setAttribute("aria-busy", String(value));
  if (value) {
    element("askKnowledgeButton").disabled = true;
    element("askKnowledgeQuestion").disabled = true;
    element("askKnowledgeMode").disabled = true;
  }
}

export function setAskKnowledgeStatus(message, kind = "info") {
  const node = element("askKnowledgeStatus");
  node.textContent = String(message || "");
  node.dataset.kind = kind;
}

export function renderAskKnowledgeResult(value) {
  const container = element("askKnowledgeResult");
  container.replaceChildren();
  container.tabIndex = -1;
  if (!value || value.status === "no_context") {
    container.appendChild(
      createSafeTextNode(
        container,
        "div",
        value?.limitations?.[0] || "Không có câu trả lời từ context local.",
        "empty",
      ),
    );
    container.focus();
    return;
  }
  const answer = (container.ownerDocument || document).createElement("article");
  answer.className = "card";
  answer.appendChild(
    createSafeTextNode(container, "p", "Câu trả lời grounded", "card-kicker"),
  );
  answer.appendChild(createSafeTextNode(container, "p", value.answer || ""));
  container.appendChild(answer);

  const indexedSources = indexedLocalSources(value.sources);
  for (const claim of Array.isArray(value.claims) ? value.claims : []) {
    const card = (container.ownerDocument || document).createElement("article");
    card.className = "card";
    card.appendChild(
      createSafeTextNode(
        container,
        "p",
        claim?.claim_id || "Claim",
        "card-kicker",
      ),
    );
    card.appendChild(createSafeTextNode(container, "p", claim?.text || ""));
    const references = boundSourceReferences(
      claim?.source_references,
      indexedSources.ids,
    );
    card.appendChild(
      createSafeTextNode(
        container,
        "p",
        references.length
          ? `Nguồn: ${references.join(", ")}`
          : "Nguồn: không có tham chiếu hợp lệ",
        "meta",
      ),
    );
    container.appendChild(card);
  }

  for (const source of indexedSources.sources) {
    appendSafeSourceCard(container, {
      kicker: `${source.source_id} · ${source?.source_label || "Nguồn local"}`,
      reference: source?.reference || "",
      title: source?.title || "Nguồn local",
    });
  }

  if (Array.isArray(value.limitations) && value.limitations.length) {
    container.appendChild(
      createSafeTextNode(
        container,
        "p",
        `Giới hạn: ${value.limitations.join(" · ")}`,
        "meta",
      ),
    );
  }
  container.focus();
}
