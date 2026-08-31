function textNode(container, tagName, text, className = "") {
  const node = (container.ownerDocument || document).createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

export function renderEmailDraftResult(container, result) {
  container.appendChild(textNode(container, "h4", "Tiêu đề"));
  container.appendChild(textNode(container, "p", result?.subject || ""));
  container.appendChild(textNode(container, "h4", "Nội dung bản nháp"));
  container.appendChild(textNode(container, "pre", result?.body || ""));
  const assumptions = Array.isArray(result?.assumptions)
    ? result.assumptions
    : [];
  if (assumptions.length) {
    container.appendChild(textNode(container, "h4", "Giả định"));
    const list = (container.ownerDocument || document).createElement("ul");
    for (const assumption of assumptions) {
      list.appendChild(textNode(container, "li", assumption));
    }
    container.appendChild(list);
  }
  return true;
}
