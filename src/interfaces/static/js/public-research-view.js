import {
  boundSourceReferences,
  createSafeTextNode,
  indexedPublicCitations,
} from "./knowledge-source-view.js";

const textNode = createSafeTextNode;

export function renderPublicResearchResult(container, result) {
  container.appendChild(textNode(container, "h4", "Kết quả"));
  container.appendChild(
    textNode(
      container,
      "pre",
      result?.summary || "Không có kết quả tổng hợp.",
    ),
  );
  const documentReference = container.ownerDocument || document;
  const indexedCitations = indexedPublicCitations(result?.citations);
  const claims = Array.isArray(result?.claims) ? result.claims : [];
  if (claims.length) {
    container.appendChild(textNode(container, "h4", "Kết luận chính"));
    const list = documentReference.createElement("ol");
    for (const claim of claims) {
      const item = textNode(container, "li", claim?.text || "");
      const citationIds = boundSourceReferences(
        claim?.citation_ids,
        indexedCitations.ids,
      );
      if (citationIds.length) {
        item.appendChild(
          textNode(container, "span", ` [${citationIds.join(", ")}]`, "meta"),
        );
      }
      list.appendChild(item);
    }
    container.appendChild(list);
  }
  const citations = indexedCitations.citations;
  if (citations.length) {
    container.appendChild(textNode(container, "h4", "Nguồn tham khảo"));
    const list = documentReference.createElement("ul");
    for (const citation of citations) {
      list.appendChild(
        textNode(
          container,
          "li",
          `${citation.citationId}: ${citation.url}`,
          "cloud-citation-url",
        ),
      );
    }
    container.appendChild(list);
  }
  return true;
}
