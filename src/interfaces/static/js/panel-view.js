import {
  positiveResourceId,
  scheduledResourceAction,
} from "./resource-actions.js";
import { dashboardRequestAllowed, currentAccessCapabilities } from "./access-capabilities.js?v=20260916-todo-preview-1";

function documentFor(container) {
  return container.ownerDocument || document;
}

function normalizeResourceSearch(value) {
  return value.normalize("NFD").replace(/\p{M}/gu, "")
    .trim().toLocaleLowerCase("vi-VN").replace(/đ/gu, "d");
}

function filterResourceEntries(entries, query, searchKey) {
  let visible = 0;
  for (const entry of entries) {
    const searchable = entry.dataset[searchKey];
    entry.hidden = Boolean(query) && !searchable?.includes(query);
    if (!entry.hidden && searchable !== undefined) visible += 1;
  }
  return visible;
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
  const timezone = currentAccessCapabilities()?.runtimeCapabilities?.timezone || "Asia/Ho_Chi_Minh";
  const timing = new Intl.DateTimeFormat("vi-VN", {
    timeZone: timezone, dateStyle: "short", timeStyle: "short",
  });
  const allDayTiming = new Intl.DateTimeFormat("vi-VN", {
    timeZone: timezone, dateStyle: "long",
  });
  const openItems = new Set(Array.from(
    container.querySelectorAll?.(".calendar-event-actions[open]") || [], (node) => node.dataset.eventId,
  ));
  renderCollection(
    container,
    items,
    (event) => {
      const card = documentFor(container).createElement("article");
      card.className = "card calendar-event";
      const start = new Date(event.start_at || "");
      if (Number.isFinite(start.getTime())) {
        const label = event.all_day === true
          ? `${allDayTiming.format(start)} · Cả ngày`
          : timing.format(start);
        card.appendChild(createTextElement(container, "p", label, "calendar-event-time"));
      }
      card.appendChild(
        createTextElement(
          container,
          "h3",
          event.title || "(Sự kiện chưa có tiêu đề)",
        ),
      );
      const id = positiveResourceId(event.id);
      const sourceLabel = event.source === "google"
        ? "Google Calendar"
        : String(event.source || "").startsWith("vault:")
          ? "Từ Vault · Chỉ đọc"
          : "";
      appendMetadata(container, card, [event.location, sourceLabel]);
      const local = !event.source || event.source === "local";
      const edit = mutable === "remote" && id !== null && local;
      const actions = edit ? documentFor(container).createElement("details") : card;
      if (edit) {
        actions.className = "calendar-event-actions";
        actions.dataset.eventId = String(id);
        actions.open = openItems.has(String(id));
        actions.appendChild(createTextElement(container, "summary", "Sửa hoặc xóa"));
        card.appendChild(actions);
      }
      appendResourceAction(container, actions, {
        action:
          mutable && (!event.source || event.source === "local")
            ? mutable === "remote" ? "delete_local_calendar_event" : "delete_calendar_event"
            : null,
        id,
        label: "Yêu cầu xóa",
      });
      if (edit) {
        const form = documentFor(container).createElement("div");
        form.className = "calendar-edit-fields";
        const titleLabel = createTextElement(container, "label", "Tiêu đề");
        const titleInput = documentFor(container).createElement("input");
        titleInput.dataset.calendarEdit = "title";
        titleInput.maxLength = 180;
        titleInput.value = event.title || "";
        titleInput.defaultValue = titleInput.value;
        titleLabel.appendChild(titleInput);
        const startLabel = createTextElement(container, "label", "Bắt đầu");
        const startInput = documentFor(container).createElement("input");
        startInput.dataset.calendarEdit = "start_at";
        startInput.type = "datetime-local";
        startInput.value = localDateTimeInputValue(event.start_at);
        startInput.defaultValue = startInput.value;
        startLabel.appendChild(startInput);
        form.appendChild(titleLabel);
        form.appendChild(startLabel);
        const update = createTextElement(container, "button", "Xem trước sửa");
        update.type = "button";
        update.className = "button button-secondary";
        update.dataset.resourceAction = "update_local_calendar_event";
        update.dataset.resourceId = String(id);
        form.appendChild(update);
        actions.appendChild(form);
      }
      return card;
    },
    "Chưa có sự kiện trong 31 ngày tới.",
  );
}

export function renderMemories(container, items, mutable = true) {
  const browser = container.parentElement;
  const search = browser?.querySelector("#memorySearch");
  const status = browser?.querySelector("#memorySearchStatus");
  if (items === null) {
    container.replaceChildren();
    if (browser) browser.hidden = true;
    if (search) {
      search.value = "";
      search.oninput = null;
    }
    if (status) status.textContent = "";
    return;
  }
  if (browser) browser.hidden = false;
  const deleteHelp = browser?.querySelector("#memoryDeleteHelp");
  if (deleteHelp) deleteHelp.hidden = !mutable;
  const labels = { general: "Chung", personal: "Cá nhân", preference: "Sở thích", work: "Công việc" };
  renderCollection(
    container,
    items,
    (memory) => {
      const card = documentFor(container).createElement("article");
      card.className = "card memory-entry";
      const id = positiveResourceId(memory.id);
      const rawCategory = typeof memory.category === "string" ? memory.category : "";
      const category = Object.hasOwn(labels, rawCategory) ? labels[rawCategory] : rawCategory || "Chung";
      const reference = id === null ? "" : `#${id}`;
      const date = String(memory.created_at || "").slice(0, 10);
      const content = String(memory.content || "(Ký ức không có nội dung)");
      card.dataset.memorySearch = normalizeResourceSearch([content, category, reference].join(" "));
      appendMetadata(container, card, [category, date.split("-").reverse().join("/"), reference]);
      card.appendChild(createTextElement(container, "p", content, "memory-content"));
      appendResourceAction(container, card, {
        action: mutable ? "delete_memory" : null,
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có ký ức nào.",
  );
  if (search && status) {
    const cards = container.querySelectorAll(".memory-entry");
    search.disabled = cards.length === 0;
    search.oninput = () => {
      const query = normalizeResourceSearch(search.value);
      const visible = filterResourceEntries(cards, query, "memorySearch");
      status.textContent = !cards.length ? "" : visible
        ? `${visible} / ${cards.length} ký ức`
        : "Không tìm thấy ký ức phù hợp.";
    };
    search.oninput();
  }
}

export function renderNotes(container, items, mutable = true, readNote) {
  const openNotes = new Set(Array.from(
    container.querySelectorAll?.("details.notes-entry[open]") || [],
    (note) => note.dataset.noteSlug,
  ));
  renderCollection(
    container,
    items,
    (note) => {
      const card = documentFor(container).createElement("details");
      card.className = "card notes-entry";
      const title = String(note.title || "Ghi chú chưa có tiêu đề");
      const tags = Array.isArray(note.tags) ? note.tags.filter((tag) => typeof tag === "string") : [];
      const slug = typeof note.slug === "string" ? note.slug : "";
      card.dataset.noteSlug = slug;
      card.dataset.noteSearch = normalizeResourceSearch([title, ...tags].join(" "));
      card.appendChild(
        createTextElement(container, "summary", title),
      );
      const id = positiveResourceId(note.id);
      appendMetadata(container, card, tags);
      const content = createTextElement(container, "pre", note.content ?? "", "note-content");
      content.setAttribute("dir", "auto");
      card.appendChild(content);
      if (readNote && slug && typeof note.content !== "string") {
        let loading = false;
        let loaded = false;
        card.ontoggle = async () => {
          if (!card.open || loading || loaded) return;
          loading = true;
          content.textContent = "Đang đọc ghi chú…";
          try {
            const detail = await readNote(slug);
            if (typeof detail?.content !== "string") throw new TypeError("Missing note content");
            content.textContent = detail.content || "Ghi chú chưa có nội dung.";
            loaded = true;
          } catch {
            content.textContent = "Không đọc được ghi chú. Đóng rồi mở lại để thử lại.";
          } finally {
            loading = false;
          }
        };
      }
      card.open = Boolean(slug && openNotes.has(slug));
      appendResourceAction(container, card, {
        action: mutable ? "delete_note" : null,
        id,
        label: "Yêu cầu xóa",
      });
      return card;
    },
    "Chưa có ghi chú hoặc ý tưởng nào.",
  );
  const search = container.parentElement?.querySelector("#notesSearch");
  const status = container.parentElement?.querySelector("#notesSearchStatus");
  if (search && status) {
    search.oninput = () => {
      const query = normalizeResourceSearch(search.value);
      const visible = filterResourceEntries(container.children, query, "noteSearch");
      status.textContent = query ? `${visible} ghi chú khớp` : "";
    };
    search.oninput();
  }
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
    `${Number(report?.managed_count || 0)} tệp được quản lý · ${Number(report?.drift_count || 0)} tệp cần xem lại · ${Number(report?.orphan_count || 0)} tệp thiếu liên kết · ${Number(report?.error_count || 0)} lỗi`,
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
