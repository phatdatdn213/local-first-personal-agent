import {
  positiveResourceId,
  scheduledResourceAction,
} from "./resource-actions.js";
import { dashboardRequestAllowed, currentAccessCapabilities } from "./access-capabilities.js?v=20260916-todo-preview-1";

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

function localDateTimeInputValue(value) {
  const instant = new Date(String(value || ""));
  if (Number.isNaN(instant.getTime())) return "";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: currentAccessCapabilities()?.runtimeCapabilities?.timezone || "Asia/Ho_Chi_Minh", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(instant).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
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

export function renderCalendarEvents(container, items, mutable = true) {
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
        event.start_at ? new Date(event.start_at).toLocaleString("vi-VN", { timeZone: currentAccessCapabilities()?.runtimeCapabilities?.timezone || "Asia/Ho_Chi_Minh", timeZoneName: "short" }) : "",
        event.source || "local",
      ]);
      appendResourceAction(container, card, {
        action:
          mutable && (!event.source || event.source === "local")
            ? mutable === "remote" ? "delete_local_calendar_event" : "delete_calendar_event"
            : null,
        id,
        label: "Yêu cầu xóa",
      });
      if (mutable === "remote" && id !== null && (!event.source || event.source === "local")) {
        const form = documentFor(container).createElement("div");
        form.className = "calendar-edit-fields";
        const titleLabel = createTextElement(container, "label", "Tiêu đề");
        const titleInput = documentFor(container).createElement("input");
        titleInput.dataset.calendarEdit = "title";
        titleInput.maxLength = 180;
        titleInput.value = event.title || "";
        titleLabel.appendChild(titleInput);
        const startLabel = createTextElement(container, "label", "Bắt đầu");
        const startInput = documentFor(container).createElement("input");
        startInput.dataset.calendarEdit = "start_at";
        startInput.type = "datetime-local";
        startInput.value = localDateTimeInputValue(event.start_at);
        startLabel.appendChild(startInput);
        form.appendChild(titleLabel);
        form.appendChild(startLabel);
        const update = createTextElement(container, "button", "Xem trước sửa");
        update.type = "button";
        update.dataset.resourceAction = "update_local_calendar_event";
        update.dataset.resourceId = String(id);
        form.appendChild(update);
        card.appendChild(form);
      }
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

export function renderNotes(container, items, mutable = true) {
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
      if (typeof note.content === "string") {
        const content = createTextElement(container, "pre", note.content, "note-content");
        content.setAttribute("dir", "auto");
        card.appendChild(content);
      }
      appendResourceAction(container, card, {
        action: mutable ? "delete_note" : null,
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có ghi chú hoặc ý tưởng nào.",
  );
}

export function renderVaultHealth(container, report) {
  container.replaceChildren();
  const status = String(report?.status || "error");
  const title = status === "healthy"
    ? "Kho ghi chú ổn định"
    : status === "review_required"
      ? "Kho ghi chú có thay đổi cần xem lại"
      : "Kho ghi chú cần kiểm tra";
  container.dataset.vaultHealth = status;
  container.appendChild(createTextElement(container, "h3", title));
  container.appendChild(createTextElement(
    container,
    "p",
    `${Number(report?.managed_count || 0)} file managed · ${Number(report?.drift_count || 0)} metadata thay đổi · ${Number(report?.orphan_count || 0)} file managed mồ côi · ${Number(report?.error_count || 0)} lỗi`,
    "meta",
  ));
  for (const item of Array.isArray(report?.items) ? report.items : []) {
    if (
      item?.status !== "metadata_review_required" ||
      !dashboardRequestAllowed("/notes/actions", { method: "POST" })
    ) continue;
    const button = documentFor(container).createElement("button");
    button.className = "button button-secondary";
    button.type = "button";
    button.dataset.resourceAction = "review_note_metadata";
    button.dataset.resourceSlug = String(item.slug || "");
    button.dataset.resourceFingerprint = String(item.fingerprint || "");
    button.textContent = "Xem trước thay đổi metadata";
    container.appendChild(button);
  }
}

export function renderScheduledTasks(container, items, mutable = true) {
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
      const action = mutable ? scheduledResourceAction(status) : null;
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
