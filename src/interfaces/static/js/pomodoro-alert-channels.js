import { POMODORO_MODES } from "./pomodoro-state.js";

const NOTIFICATION_TITLE = "Pomodoro đã hoàn thành";
const NOTIFICATION_TAG = "tro-li-pomodoro-phase";
const CHIME_MAX_PEAK_GAIN = 0.4;
const CHIME_ATTACK_SECONDS = 0.025;
const CHIME_SUSTAIN_SECONDS = 0.36;
const CHIME_FLOOR_GAIN = 0.0001;

export function normalizePomodoroAlertVolume(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric)
    ? Math.min(1, Math.max(0, numeric))
    : 0;
}

function permissionValue(value) {
  return ["default", "granted", "denied"].includes(value)
    ? value
    : "default";
}

export function pomodoroCompletionMessage(
  completedMode,
  autoContinues = false,
  reachedAutoRunTarget = false,
) {
  if (autoContinues) {
    return completedMode === POMODORO_MODES.focus
      ? "Phiên tập trung đã kết thúc. Giờ nghỉ đã tự động bắt đầu."
      : "Giờ nghỉ đã kết thúc. Phiên tập trung tiếp theo đã tự động bắt đầu.";
  }
  if (reachedAutoRunTarget) {
    return "Giờ nghỉ đã kết thúc. Chuỗi Pomodoro đã hoàn thành.";
  }
  return completedMode === POMODORO_MODES.focus
    ? "Phiên tập trung đã kết thúc. Giờ nghỉ đã sẵn sàng."
    : "Giờ nghỉ đã kết thúc. Phiên tập trung đã sẵn sàng.";
}

export function createBrowserNotificationAdapter(scope = globalThis) {
  const NotificationClass = scope?.Notification;
  const supported = typeof NotificationClass === "function";
  return Object.freeze({
    supported,
    permission() {
      if (!supported) return "unsupported";
      try {
        return permissionValue(NotificationClass.permission);
      } catch (_) {
        return "default";
      }
    },
    async requestPermission() {
      if (
        !supported ||
        typeof NotificationClass.requestPermission !== "function"
      ) {
        return "unsupported";
      }
      return permissionValue(await NotificationClass.requestPermission());
    },
    show(message) {
      if (!supported) throw new Error("notification_unsupported");
      return new NotificationClass(NOTIFICATION_TITLE, {
        body: message,
        tag: NOTIFICATION_TAG,
      });
    },
  });
}

export function schedulePomodoroChime(context, volume) {
  const safeVolume = normalizePomodoroAlertVolume(volume);
  if (
    safeVolume <= 0 ||
    !context ||
    typeof context.createOscillator !== "function" ||
    typeof context.createGain !== "function"
  ) {
    return false;
  }

  const startAt = Number(context.currentTime) || 0;
  const notes = Object.freeze([
    { frequency: 523.25, offset: 0, duration: 0.68 },
    { frequency: 659.25, offset: 0.6, duration: 0.68 },
    { frequency: 783.99, offset: 1.2, duration: 0.8 },
  ]);
  for (const note of notes) {
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const noteStart = startAt + note.offset;
    const noteStop = noteStart + note.duration;
    const peak = Math.max(
      CHIME_FLOOR_GAIN,
      Math.min(CHIME_MAX_PEAK_GAIN, safeVolume * CHIME_MAX_PEAK_GAIN),
    );
    const sustain = Math.max(CHIME_FLOOR_GAIN, peak * 0.82);

    oscillator.type = "sine";
    oscillator.frequency.setValueAtTime(note.frequency, noteStart);
    gain.gain.setValueAtTime(CHIME_FLOOR_GAIN, noteStart);
    gain.gain.exponentialRampToValueAtTime(
      peak,
      noteStart + CHIME_ATTACK_SECONDS,
    );
    gain.gain.exponentialRampToValueAtTime(
      sustain,
      noteStart + CHIME_SUSTAIN_SECONDS,
    );
    gain.gain.exponentialRampToValueAtTime(
      CHIME_FLOOR_GAIN,
      noteStop,
    );
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(noteStart);
    oscillator.stop(noteStop + 0.02);
  }
  return true;
}

export function createWebAudioAdapter(scope = globalThis) {
  const AudioContextClass =
    scope?.AudioContext ?? scope?.webkitAudioContext;
  const supported = typeof AudioContextClass === "function";
  let context = null;
  let unlocked = false;

  async function ensureRunning() {
    if (!supported) return { ok: false, reason: "unsupported" };
    try {
      if (!context || context.state === "closed") {
        context = new AudioContextClass();
      }
      if (
        context.state === "suspended" &&
        typeof context.resume === "function"
      ) {
        await context.resume();
      }
      unlocked =
        context.state === "running" || typeof context.state === "undefined";
      return {
        ok: unlocked,
        reason: unlocked ? "ready" : "locked",
      };
    } catch (_) {
      unlocked = false;
      return { ok: false, reason: "failed" };
    }
  }

  return Object.freeze({
    supported,
    isReady() {
      return (
        unlocked &&
        context !== null &&
        (context.state === "running" ||
          typeof context.state === "undefined")
      );
    },
    unlock: ensureRunning,
    async play(volume) {
      if (!supported) return { ok: false, reason: "unsupported" };
      if (!context || !unlocked) {
        return { ok: false, reason: "locked" };
      }
      const ready = await ensureRunning();
      if (!ready.ok) return ready;
      if (normalizePomodoroAlertVolume(volume) <= 0) {
        return { ok: false, reason: "muted" };
      }
      try {
        return schedulePomodoroChime(context, volume)
          ? { ok: true, reason: "played" }
          : { ok: false, reason: "failed" };
      } catch (_) {
        return { ok: false, reason: "failed" };
      }
    },
  });
}
