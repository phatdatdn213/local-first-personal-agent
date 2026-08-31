function documentFor(container) {
  return container?.ownerDocument || document;
}

export function createSafeTextNode(
  container,
  tagName,
  text,
  className = "",
) {
  const node = documentFor(container).createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

export function appendSafeSourceCard(
  container,
  { body = "", kicker = "Nguồn local", reference = "", title = "Nguồn local" } = {},
) {
  const card = documentFor(container).createElement("article");
  card.className = "card knowledge-source-card";
  card.appendChild(createSafeTextNode(container, "p", kicker, "card-kicker"));
  card.appendChild(createSafeTextNode(container, "h3", title));
  if (body) card.appendChild(createSafeTextNode(container, "p", body));
  if (reference) {
    card.appendChild(
      createSafeTextNode(
        container,
        "p",
        reference,
        "meta knowledge-source-reference",
      ),
    );
  }
  container.appendChild(card);
  return card;
}

export function renderSafeSourceList(container, values) {
  container.replaceChildren();
  const sources = Array.isArray(values)
    ? values.filter((value) => typeof value === "string" && value)
    : [];
  for (const source of sources) {
    container.appendChild(createSafeTextNode(container, "li", source));
  }
  return sources.length;
}

export function indexedLocalSources(values) {
  const sources = [];
  const ids = new Set();
  for (const source of Array.isArray(values) ? values : []) {
    const sourceId =
      typeof source?.source_id === "string" ? source.source_id.trim() : "";
    if (!sourceId || ids.has(sourceId)) continue;
    ids.add(sourceId);
    sources.push(source);
  }
  return Object.freeze({ ids, sources: Object.freeze(sources) });
}

export function boundSourceReferences(values, sourceIds) {
  if (!(sourceIds instanceof Set)) return Object.freeze([]);
  return Object.freeze(
    [...new Set(
      (Array.isArray(values) ? values : []).filter(
        (value) => typeof value === "string" && sourceIds.has(value),
      ),
    )],
  );
}

function safeHttpsUrl(value) {
  if (typeof value !== "string" || !value || value.length > 2_048) return null;
  try {
    const parsed = new URL(value);
    if (
      parsed.protocol !== "https:" ||
      parsed.username ||
      parsed.password ||
      !parsed.hostname
    ) {
      return null;
    }
    return parsed.href;
  } catch (_) {
    return null;
  }
}

export function indexedPublicCitations(values) {
  const citations = [];
  const ids = new Set();
  for (const citation of Array.isArray(values) ? values : []) {
    const citationId =
      typeof citation?.citation_id === "string"
        ? citation.citation_id.trim()
        : "";
    const url = safeHttpsUrl(citation?.url);
    if (!citationId || !url || ids.has(citationId)) continue;
    ids.add(citationId);
    citations.push(Object.freeze({ citationId, url }));
  }
  return Object.freeze({ citations: Object.freeze(citations), ids });
}
