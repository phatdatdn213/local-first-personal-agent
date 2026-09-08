import { api } from "../../api.js";

export function fetchCalendarEvents() {
  return api("/calendar?days_ahead=14&limit=50&offset=0");
}

export function stageCalendarAction(payload) {
  return api("/calendar/actions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchScheduledTasks() {
  return api("/scheduled");
}

export function fetchMemories() {
  return api("/memories");
}

export async function fetchNotes() {
  const notes = await api("/notes?limit=25&offset=0");
  if (!Array.isArray(notes)) return [];
  return Promise.all(notes.map(async (note) => {
    const slug = typeof note?.slug === "string" ? note.slug : "";
    if (!slug) return note;
    try {
      return await api(`/notes/${encodeURIComponent(slug)}`);
    } catch {
      return note;
    }
  }));
}

export function fetchVaultHealth() {
  return api("/notes/vault-health");
}

export function fetchProfile() {
  return api("/profile");
}
