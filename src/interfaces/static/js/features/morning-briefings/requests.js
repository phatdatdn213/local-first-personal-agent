import { api } from "../../api.js";

export function fetchMorningBriefingItems() {
  return api("/morning-briefings?limit=30");
}
