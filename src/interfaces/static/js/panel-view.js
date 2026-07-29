import {
  positiveResourceId,
  scheduledResourceAction,
} from "./resource-actions.js";

function documentFor(container) {
  return container.ownerDocument || document;
}

function createTextElement(container, tagName, text, className = "") {
  const node = documentFor(container).createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

function appendMetadata(container, card, parts) {
  const values = parts.filter((part) => String(part ?? "").trim());
  if (values.length) {
    card.appendChild(
      createTextElement(container, "p", values.join(" · "), "meta"),
    );
  }
}

function appendResourceAction(
  container,
  card,
  { action, id, label, danger = true },
) {
  const resourceId = positiveResourceId(id);
  if (!action || resourceId === null) return;

  const actions = documentFor(container).createElement("div");
  actions.className = "resource-actions";
  const button = createTextElement(container, "button", label);
  button.type = "button";
  button.className = danger
    ? "button button-secondary button-danger"
    : "button button-secondary";
  button.dataset.resourceAction = action;
  button.dataset.resourceId = String(resourceId);
  actions.appendChild(button);
  card.appendChild(actions);
}

function renderCollection(container, items, renderCard, emptyMessage) {
  container.replaceChildren();
  const collection = Array.isArray(items) ? items : [];
  for (const item of collection) {
    const card = renderCard(item ?? {});
    if (card) container.appendChild(card);
  }
  if (!container.children.length) {
    container.appendChild(
      createTextElement(container, "div", emptyMessage, "empty"),
    );
  }
}

export function renderCalendarEvents(container, items) {
  renderCollection(
    container,
    items,
    (event) => {
      const card = documentFor(container).createElement("article");
      card.className = "card";
      card.appendChild(
        createTextElement(
          container,
          "h3",
          event.title || "(Sự kiện chưa có tiêu đề)",
        ),
      );
      const id = positiveResourceId(event.id);
      appendMetadata(container, card, [
        id === null ? "" : `#${id}`,
        event.start_at,
        event.source || "local",
      ]);
      appendResourceAction(container, card, {
        action:
          !event.source || event.source === "local"
            ? "delete_calendar_event"
            : null,
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có sự kiện trong 14 ngày tới.",
  );
}

export function renderMemories(container, items) {
  renderCollection(
    container,
    items,
    (memory) => {
      const card = documentFor(container).createElement("article");
      card.className = "card";
      card.appendChild(
        createTextElement(
          container,
          "h3",
          memory.content || "(Ký ức không có nội dung)",
        ),
      );
      const id = positiveResourceId(memory.id);
      appendMetadata(container, card, [
        id === null ? "" : `#${id}`,
        memory.category ? `[${memory.category}]` : "",
        String(memory.created_at || "").slice(0, 10),
      ]);
      appendResourceAction(container, card, {
        action: "delete_memory",
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có ký ức nào.",
  );
}

export function renderNotes(container, items) {
  renderCollection(
    container,
    items,
    (note) => {
      const card = documentFor(container).createElement("article");
      card.className = "card";
      card.appendChild(
        createTextElement(
          container,
          "h3",
          note.title || "(Ghi chú chưa có tiêu đề)",
        ),
      );
      const id = positiveResourceId(note.id);
      appendMetadata(container, card, [
        id === null ? "" : `#${id}`,
        note.slug,
      ]);
      appendResourceAction(container, card, {
        action: "delete_note",
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có ghi chú hoặc ý tưởng nào.",
  );
}

export function renderScheduledTasks(container, items) {
  renderCollection(
    container,
    items,
    (item) => {
      const card = documentFor(container).createElement("article");
      card.className = "card";
      card.appendChild(
        createTextElement(
          container,
          "h3",
          item.title || "(Tác vụ chưa có tiêu đề)",
        ),
      );
      const id = positiveResourceId(item.id);
      const status = String(item.status || "").trim().toLowerCase();
      appendMetadata(container, card, [
        id === null ? "" : `#${id}`,
        status,
        item.run_at || item.cron,
        item.channel,
      ]);
      const action = scheduledResourceAction(status);
      appendResourceAction(container, card, {
        action,
        id,
        label:
          action === "cancel_scheduled_task"
            ? "Yêu cầu hủy"
            : "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có nhắc hoặc tác vụ tự động nào.",
  );
}

export function renderProfile(container, profile) {
  container.replaceChildren();
  if (!String(profile?.context || "").trim()) {
    container.appendChild(
      createTextElement(
        container,
        "div",
        "Hồ sơ chưa có nội dung. Bạn có thể cập nhật qua Chat.",
        "empty",
      ),
    );
    return;
  }
  const card = documentFor(container).createElement("article");
  card.className = "card";
  card.appendChild(
    createTextElement(
      container,
      "pre",
      profile?.context || "",
      "profile-context",
    ),
  );
  container.appendChild(card);
}
