function textNode(container, tagName, text, className = "") {
  const node = (container.ownerDocument || document).createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

function textItems(value) {
  return Array.isArray(value)
    ? value.filter((item) => typeof item === "string" && item.trim())
    : [];
}

function renderTextList(container, heading, values) {
  const items = textItems(values);
  if (!items.length) return;
  container.appendChild(textNode(container, "h4", heading));
  const list = (container.ownerDocument || document).createElement("ul");
  for (const item of items) {
    list.appendChild(textNode(container, "li", item));
  }
  container.appendChild(list);
}

export function renderLanguageCoachResult(container, value) {
  const result = value?.result;
  if (result?.schema_version !== "language_coach_result.v1") return false;
  const documentReference = container.ownerDocument || document;
  container.appendChild(textNode(container, "h4", "Phản hồi của Coach"));
  container.appendChild(textNode(container, "pre", result?.coach_reply || ""));
  container.appendChild(textNode(container, "h4", "Nhận xét cho người học"));
  container.appendChild(textNode(container, "p", result?.learner_feedback || ""));

  const corrections = Array.isArray(result?.corrections)
    ? result.corrections
    : [];
  if (corrections.length) {
    container.appendChild(textNode(container, "h4", "Các điểm cần sửa"));
    const list = documentReference.createElement("ol");
    for (const correction of corrections) {
      const item = documentReference.createElement("li");
      item.appendChild(
        textNode(container, "strong", correction?.category || "Điểm cần sửa"),
      );
      item.appendChild(
        textNode(container, "p", `Câu ban đầu: ${correction?.original || ""}`),
      );
      item.appendChild(
        textNode(container, "p", `Cách sửa: ${correction?.corrected || ""}`),
      );
      item.appendChild(
        textNode(container, "p", correction?.explanation || "", "meta"),
      );
      list.appendChild(item);
    }
    container.appendChild(list);
  }

  const phrases = Array.isArray(result?.useful_phrases)
    ? result.useful_phrases
    : [];
  if (phrases.length) {
    container.appendChild(textNode(container, "h4", "Cụm từ hữu ích"));
    const list = documentReference.createElement("ul");
    for (const phrase of phrases) {
      const item = documentReference.createElement("li");
      item.appendChild(textNode(container, "strong", phrase?.phrase || ""));
      item.appendChild(textNode(container, "p", phrase?.meaning || ""));
      item.appendChild(
        textNode(container, "p", `Ví dụ: ${phrase?.example || ""}`, "meta"),
      );
      list.appendChild(item);
    }
    container.appendChild(list);
  }

  container.appendChild(textNode(container, "h4", "Lượt tiếp theo"));
  container.appendChild(textNode(container, "p", result?.next_prompt || ""));
  renderTextList(container, "Giả định", result?.assumptions);
  renderTextList(container, "Lưu ý an toàn", result?.safety_notes);
  return true;
}
