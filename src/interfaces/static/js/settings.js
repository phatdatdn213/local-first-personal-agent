function statusMessage(status) {
  if (status.state === "initializing") {
    return "Đang khởi tạo Voice & Speech local trên tab này…";
  }
  if (status.state === "ready") {
    return "Voice & Speech local đã sẵn sàng trên tab này.";
  }
  if (status.state === "partial") {
    return "Chỉ một phần Voice & Speech local khả dụng; dashboard chính vẫn hoạt động.";
  }
  return "Voice & Speech đang tắt. Microphone không tự mở.";
}

export function createSettingsController({
  appearanceController,
  documentRef = globalThis.document,
  voiceRuntime,
} = {}) {
  let initialized = false;
  let appearanceBound = false;
  let voiceBound = false;
  let unsubscribeAppearance = () => {};
  let unsubscribeVoice = () => {};
  const button = () => documentRef?.getElementById?.("enableSpeechFeaturesButton");
  const statusNode = () => documentRef?.getElementById?.("settingsOptionalVoiceStatus");
  const appearanceOptions = () => [
    documentRef?.getElementById?.("appearanceThemeClean"),
    documentRef?.getElementById?.("appearanceThemeCloudy"),
    documentRef?.getElementById?.("appearanceThemeFocus"),
  ].filter(Boolean);
  const appearanceReset = () => documentRef?.getElementById?.("resetAppearanceThemeButton");
  const appearanceStatus = () => documentRef?.getElementById?.("appearanceThemeStatus");

  function render(status) {
    const node = statusNode();
    const control = button();
    if (!node || !control) return;
    node.textContent = statusMessage(status);
    node.dataset.kind = status.state === "ready"
      ? "success"
      : status.state === "partial"
        ? "warning"
        : "info";
    control.disabled = status.state === "initializing";
    control.textContent = status.state === "ready" || status.state === "partial"
      ? "Tắt Voice & Speech"
      : "Bật Voice & Speech trên tab này";
    control.setAttribute(
      "aria-pressed",
      String(status.state === "ready" || status.state === "partial"),
    );
  }

  async function handleToggle() {
    const current = voiceRuntime.getStatus();
    if (current.state === "ready" || current.state === "partial") {
      voiceRuntime.destroy();
      return;
    }
    await voiceRuntime.initialize();
  }

  function renderAppearance(snapshot) {
    const options = appearanceOptions();
    const node = appearanceStatus();
    if (!options.length || !node) return;
    for (const option of options) {
      option.checked = snapshot.themeId === option.value;
    }
    const selectedTheme = snapshot.availableThemes
      ?.find((theme) => theme.id === snapshot.themeId);
    const label = selectedTheme?.label || "Gọn gàng";
    node.dataset.kind = snapshot.persistence === "unavailable"
      ? "warning"
      : "success";
    node.textContent = snapshot.persistence === "unavailable"
      ? `Đang dùng ${label}; trình duyệt không lưu được lựa chọn.`
      : snapshot.source === "storage"
        ? `Đã đồng bộ giao diện ${label} từ tab khác.`
        : `Đang dùng giao diện ${label} trên trình duyệt này.`;
  }

  function handleAppearanceChange() {
    const option = appearanceOptions().find((candidate) => candidate.checked);
    if (!option) return;
    appearanceController.persist(option.value);
  }

  function handleAppearanceReset() {
    appearanceController.reset();
  }

  function initialize() {
    if (initialized) return false;
    if (button() && statusNode() && voiceRuntime) {
      voiceBound = true;
      button().addEventListener("click", handleToggle);
      unsubscribeVoice = voiceRuntime.subscribeStatus(render);
    }
    if (
      appearanceOptions().length
      && appearanceReset()
      && appearanceStatus()
      && appearanceController
    ) {
      appearanceBound = true;
      for (const option of appearanceOptions()) {
        option.addEventListener("change", handleAppearanceChange);
      }
      appearanceReset().addEventListener("click", handleAppearanceReset);
      unsubscribeAppearance = appearanceController.subscribe(renderAppearance);
    }
    if (!voiceBound && !appearanceBound) return false;
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return false;
    if (voiceBound) {
      button()?.removeEventListener("click", handleToggle);
      unsubscribeVoice();
      unsubscribeVoice = () => {};
      voiceRuntime.destroy();
      voiceBound = false;
    }
    if (appearanceBound) {
      for (const option of appearanceOptions()) {
        option.removeEventListener("change", handleAppearanceChange);
      }
      appearanceReset()?.removeEventListener("click", handleAppearanceReset);
      unsubscribeAppearance();
      unsubscribeAppearance = () => {};
      appearanceBound = false;
    }
    initialized = false;
    return true;
  }

  return Object.freeze({ destroy, initialize });
}
