import { element, formatLocalTime } from "./ui.js";

export const INBOX_VIEW_IDS = Object.freeze({
  captureContent: "inboxCaptureContent",
  captureForm: "inboxCaptureForm",
  inputType: "inboxInputType",
  list: "inboxList",
  nextButton: "inboxNextButton",
  pageStatus: "inboxPageStatus",
  previousButton: "inboxPreviousButton",
  refreshButton: "refreshInboxButton",
  stateFilter: "inboxStateFilter",
  status: "inboxStatus",
});

function staticNode(documentRef, tag, { className = "", id = "", text = "" } = {}) {
  const node = documentRef.createElement(tag);
  if (className) node.className = className;
  if (id) node.id = id;
  if (text) node.textContent = text;
  return node;
}

function staticOption(documentRef, value, label) {
  const option = staticNode(documentRef, "option", { text: label });
  option.value = value;
  return option;
}

export function mountInboxView(mountElement) {
  if (typeof mountElement?.replaceChildren !== "function") {
    throw new TypeError("Inbox view requires its feature mount element.");
  }
  if (mountElement.querySelector?.(`#${INBOX_VIEW_IDS.captureForm}`)) {
    return Object.freeze({ destroy: () => false });
  }
  const documentRef = mountElement.ownerDocument || globalThis.document;

  const heading = staticNode(documentRef, "div", {
    className: "panel-heading inbox-heading",
  });
  const headingCopy = staticNode(documentRef, "div");
  headingCopy.append(
    staticNode(documentRef, "h2", { text: "Hộp nhận" }),
    staticNode(documentRef, "p", {
      className: "meta",
      text: "Không tự đọc vùng sao chép, email, tệp hoặc thư mục trên máy.",
    }),
  );
  const refreshButton = staticNode(documentRef, "button", {
    className: "button button-secondary",
    id: INBOX_VIEW_IDS.refreshButton,
    text: "Tải lại",
  });
  refreshButton.type = "button";
  heading.append(headingCopy, refreshButton);

  const status = staticNode(documentRef, "p", {
    className: "meta",
    id: INBOX_VIEW_IDS.status,
    text: "Đang kiểm tra Hộp nhận trên máy…",
  });
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");

  const layout = staticNode(documentRef, "div", { className: "inbox-layout" });
  const captureForm = staticNode(documentRef, "form", {
    className: "card inbox-capture-card",
    id: INBOX_VIEW_IDS.captureForm,
  });
  captureForm.hidden = true;
  const inputTypeLabel = staticNode(documentRef, "label", { text: "Cách nhập" });
  inputTypeLabel.setAttribute("for", INBOX_VIEW_IDS.inputType);
  const inputType = staticNode(documentRef, "select", {
    id: INBOX_VIEW_IDS.inputType,
  });
  inputType.append(
    staticOption(documentRef, "text", "Văn bản"),
    staticOption(documentRef, "voice_transcript", "Bản ghi giọng nói"),
  );
  const contentLabel = staticNode(documentRef, "label", { text: "Nội dung" });
  contentLabel.setAttribute("for", INBOX_VIEW_IDS.captureContent);
  const content = staticNode(documentRef, "textarea", {
    id: INBOX_VIEW_IDS.captureContent,
  });
  content.dataset.speechInput = "true";
  content.maxLength = 1200;
  content.rows = 4;
  content.required = true;
  content.placeholder = "Ghi nhanh điều bạn muốn xử lý sau";
  const captureButton = staticNode(documentRef, "button", {
    className: "button",
    text: "Kiểm tra trước khi lưu",
  });
  captureButton.type = "submit";
  captureForm.append(
    staticNode(documentRef, "h3", { text: "Ghi nhanh" }),
    contentLabel,
    content,
    inputTypeLabel,
    inputType,
    captureButton,
  );

  const listCard = staticNode(documentRef, "div", {
    className: "card inbox-list-card",
  });
  const listToolbar = staticNode(documentRef, "div", {
    className: "inbox-list-toolbar",
  });
  const stateLabel = staticNode(documentRef, "label", { text: "Trạng thái" });
  stateLabel.setAttribute("for", INBOX_VIEW_IDS.stateFilter);
  const stateFilter = staticNode(documentRef, "select", {
    id: INBOX_VIEW_IDS.stateFilter,
  });
  stateFilter.append(
    staticOption(documentRef, "", "Cần xử lý"),
    staticOption(documentRef, "new", "Mới"),
    staticOption(documentRef, "reviewed", "Đã xem"),
    staticOption(documentRef, "converted", "Đã chuyển"),
    staticOption(documentRef, "archived", "Đã lưu trữ"),
  );
  stateLabel.append(stateFilter);
  listToolbar.append(
    staticNode(documentRef, "h3", { text: "Danh sách đã lưu" }),
    stateLabel,
  );
  const list = staticNode(documentRef, "div", { id: INBOX_VIEW_IDS.list });
  list.setAttribute("aria-busy", "false");
  const pagination = staticNode(documentRef, "nav", {
    className: "inbox-pagination",
  });
  pagination.setAttribute("aria-label", "Phân trang Hộp nhận");
  const previousButton = staticNode(documentRef, "button", {
    className: "button button-secondary",
    id: INBOX_VIEW_IDS.previousButton,
    text: "Trang trước",
  });
  previousButton.type = "button";
  const pageStatus = staticNode(documentRef, "span", {
    className: "meta",
    id: INBOX_VIEW_IDS.pageStatus,
    text: "Mục 0–0",
  });
  const nextButton = staticNode(documentRef, "button", {
    className: "button button-secondary",
    id: INBOX_VIEW_IDS.nextButton,
    text: "Trang sau",
  });
  nextButton.type = "button";
  pagination.append(previousButton, pageStatus, nextButton);
  listCard.append(listToolbar, list, pagination);
  layout.append(captureForm, listCard);

  mountElement.replaceChildren(heading, status, layout);
  mountElement.dataset.featureView = "inbox";
  let owned = true;
  return Object.freeze({
    destroy() {
      if (!owned) return false;
      mountElement.replaceChildren();
      delete mountElement.dataset.featureView;
      owned = false;
      return true;
    },
  });
}

const STATE_LABELS = Object.freeze({
  new: "Mới",
  reviewed: "Đã xem",
  converted: "Đã chuyển",
  archived: "Đã lưu trữ",
});

function textNode(tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = String(text ?? "");
  if (className) node.className = className;
  return node;
}

function renderGuidedInboxEmpty(container) {
  const empty = document.createElement("section");
  empty.className = "empty guided-empty-state";
  empty.dataset.guidedEmptyState = "inbox";
  const title = textNode("strong", "Hộp nhận đang trống.", "guided-empty-title");
  const explanation = textNode(
    "p",
    "Bạn có thể ghi nhanh một ý tưởng hoặc việc cần nhớ.",
  );
  const action = document.createElement("button");
  action.type = "button";
  action.className = "button";
  action.dataset.inboxEmptyAction = "capture";
  action.textContent = "Ghi lại điều đầu tiên";
  empty.append(title, explanation, action);
  container.append(empty);
}

export function hideInboxEmptyState() {
  const empty = element("inboxList").querySelector?.(
    '[data-guided-empty-state="inbox"]',
  );
  if (empty) empty.hidden = true;
}

function clear(node) {
  node.replaceChildren();
}

function button(label, action, itemId) {
  const node = document.createElement("button");
  node.type = "button";
  node.className = "button button-secondary";
  node.textContent = label;
  node.dataset.inboxAction = action;
  node.dataset.itemId = String(itemId);
  return node;
}

function field(label, control) {
  const wrapper = document.createElement("label");
  wrapper.append(document.createTextNode(label), control);
  return wrapper;
}

function input(type, name, placeholder = "") {
  const node = document.createElement("input");
  node.type = type;
  node.name = name;
  node.placeholder = placeholder;
  node.maxLength = name === "title" ? 180 : 64;
  return node;
}

function conversionForm(item, action, heading, controls) {
  const form = document.createElement("form");
  form.className = "inbox-conversion-form";
  form.dataset.inboxConversion = action;
  form.dataset.itemId = String(item.id);
  form.append(textNode("strong", heading), ...controls);
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.className = "button button-secondary";
  submit.textContent = "Kiểm tra trước khi chuyển";
  form.append(submit);
  return form;
}

function projectSelect(projects) {
  const select = document.createElement("select");
  select.name = "project_id";
  for (const project of projects) {
    const option = document.createElement("option");
    option.value = String(project.id);
    option.textContent = project.title;
    select.append(option);
  }
  if (!projects.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "Chưa có mục tiêu đang làm hoặc tạm dừng";
    select.append(option);
    select.disabled = true;
  }
  return select;
}

function renderConversions(item, projects, options = {}) {
  const { todoEnabled = true, noteEnabled = true, projectEnabled = true } = options;
  const container = document.createElement("div");
  container.className = "inbox-conversions";
  if (todoEnabled) {
    const todoTitle = input("text", "title", "Tiêu đề công việc");
    todoTitle.required = true;
    const dueAt = input("date", "due_at");
    container.append(
      conversionForm(item, "convert_inbox_to_todo", "Chuyển thành công việc", [
        field("Tiêu đề", todoTitle),
        field("Hạn tùy chọn", dueAt),
      ]),
    );
  }
  if (noteEnabled) {
    const noteTitle = input("text", "title", "Tiêu đề ghi chú");
    noteTitle.required = true;
    container.append(
      conversionForm(item, "convert_inbox_to_note", "Chuyển thành ghi chú", [
        field("Tiêu đề", noteTitle),
      ]),
    );
  }
  if (projectEnabled) {
    container.append(
      conversionForm(item, "link_inbox_to_project", "Gắn vào mục tiêu", [
        field("Mục tiêu", projectSelect(projects)),
      ]),
    );
  }
  return container;
}

function renderItem(item, projects, options = {}) {
  const {
    remoteInbox = false,
    triageEnabled = true,
    todoEnabled = true,
    noteEnabled = true,
    projectEnabled = true,
    conversionOpen = false,
  } = options;
  const article = document.createElement("article");
  article.className = "inbox-item";
  const heading = document.createElement("div");
  heading.className = "inbox-item-heading";
  const badge = textNode("span", STATE_LABELS[item.state] || item.state, "inbox-state-badge");
  badge.dataset.state = item.state;
  heading.append(
    badge,
    textNode("span", item.input_type === "voice_transcript" ? "Bản ghi giọng nói" : "Văn bản", "meta"),
  );
  const content = textNode("p", item.content, "inbox-item-content");
  const metadata = textNode(
    "p",
    `Cập nhật ${formatLocalTime(item.updated_at)}${!remoteInbox && item.suggested_conversion ? ` · Gợi ý theo quy tắc: ${item.suggested_conversion}` : ""}`,
    "meta",
  );
  const actions = document.createElement("div");
  actions.className = "inbox-item-actions";
  if (triageEnabled && item.state === "new") {
    actions.append(
      button("Đánh dấu đã xem", "review_inbox_item", item.id),
      button("Lưu trữ", "archive_inbox_item", item.id),
    );
  } else if (triageEnabled && item.state === "reviewed") {
    actions.append(button("Lưu trữ", "archive_inbox_item", item.id));
  }
  article.append(heading, content, metadata, actions);
  if (
    item.state === "reviewed" &&
    (todoEnabled || noteEnabled || projectEnabled || !remoteInbox)
  ) {
    const menu = textNode("details", "", "inbox-conversion-menu");
    menu.dataset.itemId = String(item.id);
    menu.open = conversionOpen;
    menu.append(textNode("summary", "Chọn cách xử lý"), renderConversions(
      item, projects, {
        todoEnabled,
        noteEnabled: remoteInbox ? noteEnabled : true,
        projectEnabled: remoteInbox ? projectEnabled : true,
      },
    ));
    article.append(menu);
  }
  if (item.state === "converted" && item.conversion_type) {
    article.append(
      textNode(
        "p",
        `Đã chuyển thành ${item.conversion_type} #${item.target_id}.`,
        "meta",
      ),
    );
  }
  return article;
}

export function renderInboxPage(
  page,
  projects,
  onAction,
  {
    guidedEmpty = true,
    remoteInbox = false,
    triageEnabled = !remoteInbox,
    todoEnabled = !remoteInbox,
    noteEnabled = !remoteInbox,
    projectEnabled = !remoteInbox,
  } = {},
) {
  const container = element("inboxList");
  const openConversions = new Set(
    Array.from(container.querySelectorAll(".inbox-conversion-menu[open]"), (menu) => menu.dataset.itemId),
  );
  clear(container);
  const items = Array.isArray(page?.items) ? page.items : [];
  if (!items.length) {
    if (guidedEmpty) {
      renderGuidedInboxEmpty(container);
    } else {
      container.append(
        textNode("p", "Không có mục nào trong bộ lọc này.", "meta"),
      );
    }
  }
  for (const item of items) {
    container.append(
      renderItem(item, projects, {
        remoteInbox,
        triageEnabled,
        todoEnabled,
        noteEnabled,
        projectEnabled,
        conversionOpen: openConversions.has(String(item.id)),
      }),
    );
  }
  container.onclick = (event) => {
    const emptyAction = event.target.closest(
      "button[data-inbox-empty-action]",
    );
    if (emptyAction?.dataset.inboxEmptyAction === "capture") {
      element("inboxCaptureContent").focus();
      return;
    }
    if (!triageEnabled) return;
    const target = event.target.closest("button[data-inbox-action]");
    if (!target) return;
    onAction({
      action: target.dataset.inboxAction,
      item_id: Number(target.dataset.itemId),
    });
  };
  container.onsubmit = (event) => {
    if (remoteInbox && !todoEnabled && !noteEnabled && !projectEnabled) return;
    const form = event.target.closest("form[data-inbox-conversion]");
    if (!form) return;
    event.preventDefault();
    const data = new FormData(form);
    const payload = {
      action: form.dataset.inboxConversion,
      item_id: Number(form.dataset.itemId),
    };
    if (data.get("title")) payload.title = String(data.get("title"));
    if (data.get("due_at")) payload.due_at = String(data.get("due_at"));
    if (data.get("project_id")) payload.project_id = Number(data.get("project_id"));
    onAction(payload);
  };
  const offset = Number(page?.offset) || 0;
  element("inboxPageStatus").textContent = items.length
    ? `Mục ${offset + 1}–${offset + items.length}`
    : "Không có mục";
  element("inboxPreviousButton").disabled = offset === 0;
  element("inboxNextButton").disabled = page?.has_more !== true;
  return { hasMore: page?.has_more === true };
}

export function setInboxPermissions({
  readEnabled,
  captureEnabled,
  remoteInbox = false,
}) {
  for (const control of document.querySelectorAll(
    "#inbox input, #inbox textarea, #inbox select, #inbox button",
  )) {
    control.disabled = !readEnabled;
  }
  const captureForm = element("inboxCaptureForm");
  captureForm.hidden = !captureEnabled;
  for (const control of captureForm.querySelectorAll("input, textarea, select, button")) {
    control.disabled = !captureEnabled;
  }
  const inputType = element("inboxInputType");
  inputType.value = remoteInbox ? "text" : inputType.value;
  inputType.hidden = remoteInbox;
  const inputTypeLabel = inputType.closest?.("label") || inputType.previousElementSibling;
  if (inputTypeLabel) inputTypeLabel.hidden = remoteInbox;
  const content = element("inboxCaptureContent");
  if (remoteInbox) {
    delete content.dataset.speechInput;
  } else {
    content.dataset.speechInput = "true";
  }
  element("refreshInboxButton").disabled = false;
}

export function setInboxEnabled(enabled) {
  setInboxPermissions({ readEnabled: enabled, captureEnabled: enabled });
}

export { STATE_LABELS };
