import { api } from "../../api.js";
import {
  currentAccessCapabilities,
  dashboardRequestAllowed,
} from "../../access-capabilities.js?v=20260916-todo-preview-1";
import { rememberActiveSession } from "../../session.js";
import { state } from "../../state.js";

const PATH = "/data-deletion";
const CONFIRMATION = "XÓA TOÀN BỘ";
const PREVIEW_REQUEST = { method: "POST", isolatedProposal: true };
const RECEIPT_STATES = {
  completed: "Đã xóa", not_applied: "Chưa xóa", unconfirmed: "Chưa xác nhận · kiểm tra trước khi thao tác lại",
};

export function mountDataDeletion(root, approvalPort) {
  const control = (name) => root.querySelector(`#dataDeletion${name}`);
  const group = control("Group");
  const scope = control("Scope");
  const item = control("Item");
  const one = control("One");
  const all = control("All");
  const prev = control("Prev");
  const next = control("Next");
  const status = control("Status");
  const history = control("History");
  const listeners = new AbortController();
  let offset = 0;
  let revision = 0;
  let hasMore = false;
  let busy = false;

  async function refreshHistory(ticket, auth) {
    try {
      const data = await api(`${PATH}/history`);
      if (ticket !== revision || auth !== state.authRevision) return;
      const list = root.ownerDocument.createElement("ul");
      for (const receipt of data.items) {
        const row = root.ownerDocument.createElement("li");
        const label = [...group.options].find((option) => option.value === receipt.group_name)?.text;
        const when = new Date(receipt.updated_at).toLocaleString("vi-VN");
        row.textContent = [
          RECEIPT_STATES[receipt.state], label || receipt.group_name,
          receipt.item_id == null ? `${receipt.item_count} mục` : `#${receipt.item_id}`,
          when, `Tra cứu: ${receipt.action_id}`,
          receipt.backup_id && `Sao lưu: ${receipt.backup_id}`,
        ].filter(Boolean).join(" · ");
        list.append(row);
      }
      if (data.items.length) history.replaceChildren(list);
      else history.textContent = "Chưa có biên nhận xóa.";
    } catch {
      if (ticket === revision && auth === state.authRevision) {
        history.textContent = "Không đọc được lịch sử xóa. Hãy tải lại trang để kiểm tra.";
      }
    }
  }

  function updateButtons() {
    const groupLabel = group.selectedOptions?.[0]?.textContent;
    if (scope && groupLabel) {
      scope.textContent = group.value === "todos"
        ? "Xóa cả nhóm Công việc gồm cả việc đang làm, đã hoàn thành và đã lưu trữ. Số mục sẽ hiện trong Cần quyết định."
        : `Phạm vi hiện tại là nhóm ${groupLabel}. Số mục sẽ hiện trong Cần quyết định.`;
    }
    group.disabled = item.disabled = busy;
    prev.disabled = busy || offset === 0;
    next.disabled = busy || !hasMore;
    one.disabled = busy || !item.value;
    all.disabled = busy;
  }

  async function refresh(newOffset = offset) {
    root.hidden = !currentAccessCapabilities() ||
      !dashboardRequestAllowed(PATH) || !dashboardRequestAllowed(PATH, PREVIEW_REQUEST);
    if (root.hidden || !root.open || busy) return;
    const ticket = ++revision;
    const auth = state.authRevision;
    busy = true;
    updateButtons();
    void refreshHistory(ticket, auth);
    try {
      const query = new URLSearchParams({ group: group.value, offset: String(newOffset) });
      const data = await api(`${PATH}?${query}`);
      if (ticket !== revision || auth !== state.authRevision) return;
      const selected = item.value;
      item.replaceChildren();
      const placeholder = root.ownerDocument.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "Chọn một mục";
      item.append(placeholder);
      for (const row of data.items) {
        const option = root.ownerDocument.createElement("option");
        option.value = String(row.id);
        option.textContent = `#${row.id} · ${row.label}`;
        item.append(option);
      }
      if (data.items.some((row) => String(row.id) === selected)) item.value = selected;
      offset = newOffset;
      hasMore = data.has_more === true;
      status.textContent = data.items.length ? "" : "Không có mục trên trang này.";
    } catch (error) {
      if (ticket !== revision || auth !== state.authRevision) return;
      item.replaceChildren();
      hasMore = false;
      status.textContent = error.message;
    } finally {
      if (ticket === revision) {
        busy = false;
        updateButtons();
      }
    }
  }

  async function preview(bulk) {
    if (busy || root.hidden || (!bulk && !item.value)) return;
    const auth = state.authRevision;
    busy = true;
    status.textContent = "Đang chuẩn bị bản xem trước…";
    updateButtons();
    try {
      const selection = bulk ? { confirmation: CONFIRMATION } : { item_id: Number(item.value) };
      const data = await api(PATH, {
        ...PREVIEW_REQUEST, body: JSON.stringify({ group: group.value, ...selection }),
      });
      if (listeners.signal.aborted || auth !== state.authRevision) return;
      rememberActiveSession(data.session_id, "local_assistant");
      approvalPort.captureSource("profile", bulk ? all : one);
      approvalPort.render([data.pending_approval]);
      status.textContent = "Hãy kiểm tra phạm vi trong Cần quyết định.";
    } catch (error) {
      if (auth === state.authRevision) status.textContent = error.message;
    } finally {
      busy = false;
      updateButtons();
    }
  }

  const listen = (target, event, callback) =>
    target.addEventListener(event, callback, { signal: listeners.signal });
  listen(root, "toggle", () => { if (root.open) void refresh(); });
  listen(group, "change", () => void refresh(0));
  listen(item, "change", updateButtons);
  listen(prev, "click", () => void refresh(offset - 50));
  listen(next, "click", () => void refresh(offset + 50));
  listen(one, "click", () => void preview(false));
  listen(all, "click", () => void preview(true));
  updateButtons();
  return Object.freeze({
    refresh,
    destroy() {
      listeners.abort();
      revision += 1;
    },
  });
}
