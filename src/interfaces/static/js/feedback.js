let toastTimer = null;

export function showToast(message, { duration = 3600 } = {}) {
  const region = document.getElementById("toastRegion");
  if (!region) return;
  region.textContent = String(message || "");
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  if (!region.textContent || duration <= 0) return;
  toastTimer = window.setTimeout(() => {
    region.textContent = "";
    toastTimer = null;
  }, duration);
}

export function clearToast() {
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = null;
  const region = document.getElementById("toastRegion");
  if (region) region.textContent = "";
}
