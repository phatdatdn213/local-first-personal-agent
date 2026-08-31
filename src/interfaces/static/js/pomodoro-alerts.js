import {
  claimPomodoroPhaseAlert,
  loadPomodoroAlertSettings,
  savePomodoroAlertSettings,
} from "./pomodoro-alert-state.js";
import {
  createBrowserNotificationAdapter,
  createWebAudioAdapter,
  normalizePomodoroAlertVolume,
  pomodoroCompletionMessage,
} from "./pomodoro-alert-channels.js?v=20260805-focus-cycle-2";
import {
  POMODORO_EVENTS,
  subscribePomodoroEvents,
} from "./pomodoro-events.js";
import { element } from "./ui.js";

const ALERT_ELEMENT_IDS = Object.freeze([
  "pomodoroPhaseAlert",
  "pomodoroPhaseAlertMessage",
  "pomodoroDismissAlertButton",
  "pomodoroSoundEnabled",
  "pomodoroSoundVolume",
  "pomodoroSoundVolumeValue",
  "pomodoroTestSoundButton",
  "pomodoroNotificationButton",
  "pomodoroNotificationPermissionStatus",
  "pomodoroAlertSettingsStatus",
  "pomodoroStartPauseButton",
  "startDailyFocusButton",
]);

function phaseIdFromEvent(event) {
  const candidate =
    event?.transition?.phaseId ?? event?.previous?.phaseId ?? null;
  if (typeof candidate !== "string") return null;
  const phaseId = candidate.trim();
  return phaseId && phaseId.length <= 128 ? phaseId : null;
}

function collectElements(getElement) {
  const elements = {};
  try {
    for (const id of ALERT_ELEMENT_IDS) {
      const candidate = getElement(id);
      if (!candidate) return null;
      elements[id] = candidate;
    }
  } catch (_) {
    return null;
  }
  return elements;
}

export function createPomodoroAlertController({
  getElement = element,
  subscribeEvents = subscribePomodoroEvents,
  loadSettings = loadPomodoroAlertSettings,
  saveSettings = savePomodoroAlertSettings,
  claimPhase = claimPomodoroPhaseAlert,
  notification = createBrowserNotificationAdapter(),
  audio = createWebAudioAdapter(),
  documentRef = globalThis.document,
  windowRef = globalThis.window,
  now = () => Date.now(),
} = {}) {
  let initialized = false;
  let elements = null;
  let settings = null;
  let unsubscribe = null;
  const locallyAlertedPhases = new Set();
  const listeners = [];

  function listen(target, type, callback) {
    if (!target?.addEventListener) return;
    target.addEventListener(type, callback);
    listeners.push({ target, type, callback });
  }

  function setSettingsStatus(message) {
    elements.pomodoroAlertSettingsStatus.textContent = message;
  }

  function renderPermissionStatus() {
    const button = elements.pomodoroNotificationButton;
    const status = elements.pomodoroNotificationPermissionStatus;
    if (!notification.supported) {
      button.disabled = true;
      button.textContent = "Trình duyệt không hỗ trợ";
      status.textContent =
        "Trình duyệt này không hỗ trợ desktop notification.";
      return;
    }

    const permission = notification.permission();
    if (permission === "granted") {
      button.disabled = true;
      button.textContent = "Desktop notification đã bật";
      status.textContent =
        "Quyền desktop notification đã được cấp cho dashboard.";
    } else if (permission === "denied") {
      button.disabled = true;
      button.textContent = "Desktop notification bị chặn";
      status.textContent =
        "Quyền đang bị chặn. Hãy bật lại trong cài đặt trình duyệt " +
        "hoặc macOS.";
    } else {
      button.disabled = false;
      button.textContent = "Bật desktop notification";
      status.textContent =
        "Desktop notification chưa được cấp; cảnh báo trong trang vẫn hoạt động.";
    }
  }

  function renderSoundSettings() {
    const percent = Math.round(
      normalizePomodoroAlertVolume(settings.volume) * 100,
    );
    elements.pomodoroSoundEnabled.checked = settings.soundEnabled;
    elements.pomodoroSoundVolume.value = String(percent);
    elements.pomodoroSoundVolumeValue.value = `${percent}%`;
    elements.pomodoroSoundVolumeValue.textContent = `${percent}%`;
    elements.pomodoroSoundVolume.disabled = !settings.soundEnabled;
    elements.pomodoroTestSoundButton.disabled =
      !settings.soundEnabled || !audio.supported;

    if (!settings.soundEnabled) {
      setSettingsStatus("Âm thanh khi hết phiên đang tắt.");
    } else if (!audio.supported) {
      setSettingsStatus(
        "Trình duyệt này không hỗ trợ Web Audio; đồng hồ vẫn hoạt động.",
      );
    } else if (percent === 0) {
      setSettingsStatus("Âm thanh đang bật nhưng âm lượng là 0%.");
    } else if (audio.isReady()) {
      setSettingsStatus("Âm thanh đã sẵn sàng.");
    } else {
      setSettingsStatus(
        "Âm thanh sẽ được mở khóa khi bạn bấm Bắt đầu hoặc Thử âm thanh.",
      );
    }
  }

  function persistSettings(nextSettings) {
    let result;
    try {
      result = saveSettings(nextSettings);
    } catch (_) {
      result = { settings: nextSettings, persisted: false };
    }
    settings = result?.settings ?? nextSettings;
    renderSoundSettings();
    if (result?.persisted !== true) {
      setSettingsStatus(
        "Không thể lưu cấu hình; lựa chọn chỉ còn hiệu lực trong tab này.",
      );
    }
  }

  async function unlockSound({ playTest = false } = {}) {
    if (!settings.soundEnabled || !audio.supported) {
      renderSoundSettings();
      return false;
    }
    let unlocked;
    try {
      unlocked = await audio.unlock();
    } catch (_) {
      unlocked = { ok: false, reason: "failed" };
    }
    if (!unlocked?.ok) {
      setSettingsStatus(
        "Không thể mở khóa âm thanh. Hãy kiểm tra tab có bị tắt tiếng hay không.",
      );
      return false;
    }
    if (!playTest) {
      renderSoundSettings();
      return true;
    }
    let played;
    try {
      played = await audio.play(settings.volume);
    } catch (_) {
      played = { ok: false, reason: "failed" };
    }
    if (played?.ok) {
      setSettingsStatus("Đã phát âm thanh thử.");
      return true;
    }
    setSettingsStatus(
      played?.reason === "muted"
        ? "Âm lượng đang là 0%; hãy tăng âm lượng rồi thử lại."
        : "Không thể phát âm thanh thử trong tab này.",
    );
    return false;
  }

  async function requestNotificationPermission() {
    const button = elements.pomodoroNotificationButton;
    button.disabled = true;
    button.textContent = "Đang xin quyền…";
    try {
      await notification.requestPermission();
      renderPermissionStatus();
    } catch (_) {
      button.disabled = false;
      button.textContent = "Bật desktop notification";
      elements.pomodoroNotificationPermissionStatus.textContent =
        "Không thể xin quyền desktop notification; " +
        "cảnh báo trong trang vẫn hoạt động.";
    }
  }

  function showInPageAlert(message) {
    elements.pomodoroPhaseAlertMessage.textContent = message;
    elements.pomodoroPhaseAlert.hidden = false;
  }

  function showDesktopNotification(message) {
    if (
      !notification.supported ||
      notification.permission() !== "granted"
    ) {
      renderPermissionStatus();
      return false;
    }
    try {
      notification.show(message);
      return true;
    } catch (_) {
      elements.pomodoroNotificationPermissionStatus.textContent =
        "Desktop notification lỗi; cảnh báo vẫn được giữ trong dashboard.";
      return false;
    }
  }

  async function playCompletionSound() {
    if (!settings.soundEnabled) return false;
    let played;
    try {
      played = await audio.play(settings.volume);
    } catch (_) {
      played = { ok: false, reason: "failed" };
    }
    if (played?.ok) {
      setSettingsStatus("Đã phát chuông kết thúc phiên.");
      return true;
    }
    if (played?.reason === "locked") {
      setSettingsStatus(
        "Phiên đã xong nhưng âm thanh chưa được mở khóa; hãy bấm Thử âm thanh.",
      );
    } else if (played?.reason === "muted") {
      setSettingsStatus("Phiên đã xong nhưng âm lượng đang là 0%.");
    } else if (played?.reason === "unsupported") {
      setSettingsStatus("Trình duyệt này không hỗ trợ Web Audio.");
    } else {
      setSettingsStatus(
        "Không thể phát chuông; cảnh báo trong trang vẫn hoạt động.",
      );
    }
    return false;
  }

  function handlePomodoroEvent(event) {
    if (event?.type !== POMODORO_EVENTS.phaseCompleted) return;
    const message = pomodoroCompletionMessage(
      event?.transition?.completedMode,
      event?.transition?.autoContinues === true,
      event?.transition?.reachedAutoRunTarget === true,
    );
    showInPageAlert(message);

    const phaseId = phaseIdFromEvent(event);
    const localKey =
      phaseId ??
      `${Number(event?.occurredAt) || 0}:${event?.transition?.completedMode || "unknown"}`;
    if (locallyAlertedPhases.has(localKey)) return;
    locallyAlertedPhases.add(localKey);

    if (phaseId !== null) {
      try {
        if (!claimPhase(phaseId, now())?.claimed) return;
      } catch (_) {
        // The in-tab set still provides best-effort dedupe.
      }
    }
    showDesktopNotification(message);
    void playCompletionSound();
  }

  function initialize() {
    if (initialized) return true;
    elements = collectElements(getElement);
    if (elements === null) return false;
    try {
      settings = loadSettings();
    } catch (_) {
      settings = {
        version: 1,
        soundEnabled: false,
        volume: 0.6,
      };
    }
    renderSoundSettings();
    renderPermissionStatus();

    listen(elements.pomodoroSoundEnabled, "change", () => {
      persistSettings({
        ...settings,
        soundEnabled: elements.pomodoroSoundEnabled.checked === true,
      });
    });
    listen(elements.pomodoroSoundVolume, "input", () => {
      settings = {
        ...settings,
        volume: normalizePomodoroAlertVolume(
          Number(elements.pomodoroSoundVolume.value) / 100,
        ),
      };
      renderSoundSettings();
    });
    listen(elements.pomodoroSoundVolume, "change", () => {
      persistSettings(settings);
    });
    listen(elements.pomodoroTestSoundButton, "click", () => {
      void unlockSound({ playTest: true });
    });
    listen(elements.pomodoroNotificationButton, "click", () => {
      void requestNotificationPermission();
    });
    listen(elements.pomodoroDismissAlertButton, "click", () => {
      elements.pomodoroPhaseAlert.hidden = true;
    });
    for (const startButton of [
      elements.pomodoroStartPauseButton,
      elements.startDailyFocusButton,
    ]) {
      listen(startButton, "click", () => {
        void unlockSound();
      });
    }
    listen(documentRef, "visibilitychange", () => {
      if (!documentRef.hidden) renderPermissionStatus();
    });
    listen(windowRef, "pageshow", renderPermissionStatus);
    listen(windowRef, "focus", renderPermissionStatus);
    unsubscribe = subscribeEvents(handlePomodoroEvent);
    initialized = true;
    return true;
  }

  function destroy() {
    if (!initialized) return;
    unsubscribe?.();
    for (const { target, type, callback } of listeners) {
      target.removeEventListener?.(type, callback);
    }
    listeners.length = 0;
    unsubscribe = null;
    initialized = false;
  }

  return Object.freeze({
    initialize,
    destroy,
    handlePomodoroEvent,
    requestNotificationPermission,
    unlockSound,
  });
}

let defaultController = null;

export function initializePomodoroAlerts() {
  if (defaultController === null) {
    defaultController = createPomodoroAlertController();
  }
  return defaultController.initialize();
}

export function destroyPomodoroAlerts() {
  if (defaultController === null) return false;
  defaultController.destroy();
  defaultController = null;
  return true;
}
