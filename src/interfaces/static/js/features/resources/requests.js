import { api } from "../../api.js";

export function fetchCalendarEvents() {
  return api("/calendar?days_ahead=14&limit=50&offset=0");
}

export function stageCalendarAction(payload) {
  return api("/calendar/actions", {
    method: "POST",
    isolatedProposal: true,
    body: JSON.stringify(payload),
  });
}

export function fetchScheduledTasks() {
  return api("/scheduled");
}

export function fetchMemories() {
  return api("/memories");
}

export function fetchNotes() {
  return api("/notes?limit=25&offset=0");
}

export function fetchNote(slug) {
  return api(`/notes/${encodeURIComponent(slug)}`);
}

export function fetchVaultHealth() {
  return api("/notes/vault-health");
}

export function fetchProfile() {
  return api("/profile");
}
