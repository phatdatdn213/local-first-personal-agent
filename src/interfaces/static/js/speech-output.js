import {
  OUTPUT_LANGUAGE_FOLLOW_INPUT,
  normalizeSpeechOutputLanguage,
  normalizeSpeechOutputRate,
  prepareSpeechOutputText,
} from "./speech-output-state.js";
import { createLocalSpeechSynthesisAdapter } from "./speech-synthesis-adapter.js";

const STATUS_KIND = Object.freeze({
  error: "error",
  ready: "success",
  speaking: "listening",
  warning: "warning",
});
const DEFAULT_CHUNK_TIMEOUT_MILLISECONDS = 45_000;
const CHAT_RESPONSE_PURPOSE = "chat_response";
const DEFAULT_MESSAGE_PURPOSE = "voice_dialogue";

function normalizedPurpose(value) {
  const purpose = String(value ?? "").trim();
  return /^[a-z][a-z0-9_-]{0,39}$/u.test(purpose)
    ? purpose
    : DEFAULT_MESSAGE_PURPOSE;
}

function boundedFailureReason(value) {
  return value === "local_voice_unavailable"
    ? value
    : "synthesis_failed";
}

function languageLabel(language) {
  return language === "en-US" ? "English" : "Tiếng Việt";
}

export function createSpeechOutputController({
  adapter = createLocalSpeechSynthesisAdapter(globalThis),
  chunkTimeoutMilliseconds = DEFAULT_CHUNK_TIMEOUT_MILLISECONDS,
  clearTimeoutFn = globalThis.clearTimeout?.bind(globalThis) ?? (() => {}),
  documentRef = globalThis.document,
  windowRef = globalThis,
  onBeforeStart = () => {},
  setTimeoutFn = globalThis.setTimeout?.bind(globalThis) ?? (() => null),
} = {}) {
  const autoReadControl = documentRef?.getElementById?.(
    "autoReadChatResponse",
  );
  const inputLanguageControl = documentRef?.getElementById?.(
    "speechInputLanguage",
  );
  const languageControl = documentRef?.getElementById?.(
    "speechOutputLanguage",
  );
  const rateControl = documentRef?.getElementById?.("speechOutputRate");
  const readButton = documentRef?.getElementById?.(
    "readChatResponseButton",
  );
  const status = documentRef?.getElementById?.("speechOutputStatus");
  const stopButton = documentRef?.getElementById?.(
    "stopSpeechOutputButton",
  );
  const chatPlayback = documentRef?.getElementById?.("chatPlayback");
  const chatListen = documentRef?.getElementById?.("chatListenButton");
  const chatStop = documentRef?.getElementById?.("chatStopListeningButton");
  const chatStatus = documentRef?.getElementById?.("chatPlaybackStatus");
  const effectiveChunkTimeoutMilliseconds =
    Number.isFinite(Number(chunkTimeoutMilliseconds)) &&
    Number(chunkTimeoutMilliseconds) > 0
      ? Math.min(120_000, Number(chunkTimeoutMilliseconds))
      : DEFAULT_CHUNK_TIMEOUT_MILLISECONDS;

  let destroyed = false;
  let generation = 0;
  let initialized = false;
  let chunkTimer = null;
  let messageCompletion = null;
  let preparedResponse = prepareSpeechOutputText("");
  let speaking = false;
  let unsubscribeVoices = () => {};

  function clearChunkTimer() {
    if (chunkTimer === null) return;
    clearTimeoutFn(chunkTimer);
    chunkTimer = null;
  }

  function settleMessage(result) {
    const completion = messageCompletion;
    messageCompletion = null;
    completion?.(Object.freeze(result));
  }

  function setStatus(message, kind = "ready") {
    for (const node of [status, chatStatus]) {
      if (!node) continue;
      node.textContent = message;
      node.dataset.kind = STATUS_KIND[kind] ?? STATUS_KIND.ready;
    }
  }

  function selectedLanguage() {
    return normalizeSpeechOutputLanguage(
      languageControl?.value ?? OUTPUT_LANGUAGE_FOLLOW_INPUT,
      inputLanguageControl?.value,
    );
  }

  function selectedRate() {
    return normalizeSpeechOutputRate(rateControl?.value);
  }

  function localVoiceAvailable() {
    return adapter.supported && adapter.hasLocalVoice(selectedLanguage());
  }

  function updateControls() {
    const hasResponse = preparedResponse.chunks.length > 0;
    const hasVoice = localVoiceAvailable();
    if (readButton) {
      readButton.disabled = destroyed || speaking || !hasResponse || !hasVoice;
    }
    if (stopButton) {
      stopButton.hidden = !speaking;
      stopButton.disabled = destroyed || !speaking;
    }
    if (chatPlayback) chatPlayback.hidden = destroyed || !hasResponse;
    if (chatListen) chatListen.disabled = destroyed || speaking || !hasResponse || !hasVoice;
    if (chatStop) chatStop.hidden = destroyed || !speaking;
    if (autoReadControl) autoReadControl.disabled = destroyed || !hasVoice;
    if (languageControl) languageControl.disabled = destroyed || !adapter.supported;
    if (rateControl) rateControl.disabled = destroyed || !adapter.supported;
  }

  function announceAvailability({ preserveResponseNotice = false } = {}) {
    updateControls();
    if (!adapter.supported) {
      setStatus(
        "Trình duyệt chưa hỗ trợ đọc câu trả lời bằng giọng local.",
        "warning",
      );
      return;
    }
    const language = selectedLanguage();
    if (!adapter.hasLocalVoice(language)) {
      setStatus(
        `Chưa tìm thấy giọng ${languageLabel(language)} local trên máy.`,
        "warning",
      );
      return;
    }
    if (preserveResponseNotice && preparedResponse.chunks.length > 0) return;
    setStatus("Sẵn sàng đọc bằng giọng local trên máy.");
  }

  function finish(token) {
    if (destroyed || token !== generation) return;
    clearChunkTimer();
    speaking = false;
    updateControls();
    setStatus(
      preparedResponse.truncated
        ? "Đã đọc phần đầu của câu trả lời; nội dung quá dài đã được giới hạn."
        : "Đã đọc xong câu trả lời.",
    );
  }

  function fail(token, reason = "synthesis_failed") {
    if (destroyed || token !== generation) return;
    clearChunkTimer();
    generation += 1;
    speaking = false;
    adapter.cancel();
    updateControls();
    const message =
      reason === "local_voice_unavailable"
        ? `Không còn giọng ${languageLabel(selectedLanguage())} local khả dụng.`
        : reason === "timeout"
          ? "Giọng đọc không phản hồi; đã dừng để tránh treo dashboard."
          : "Không thể đọc câu trả lời bằng giọng local.";
    setStatus(message, "error");
  }

  function speakPreparedResponse() {
    if (destroyed || speaking || preparedResponse.chunks.length === 0) {
      return false;
    }
    if (documentRef?.hidden === true) {
      setStatus(
        "Hãy mở dashboard trước khi đọc câu trả lời.",
        "warning",
      );
      return false;
    }
    const language = selectedLanguage();
    if (!adapter.hasLocalVoice(language)) {
      announceAvailability();
      return false;
    }

    try {
      if (onBeforeStart({ purpose: CHAT_RESPONSE_PURPOSE }) === false) {
        setStatus(
          "Microphone đang được một chức năng khác sử dụng; chưa bắt đầu đọc.",
          "warning",
        );
        return false;
      }
    } catch (_) {
      setStatus(
        "Không thể chuyển an toàn từ microphone sang giọng đọc.",
        "error",
      );
      return false;
    }
    adapter.cancel();
    generation += 1;
    const token = generation;
    const chunks = preparedResponse.chunks;
    const rate = selectedRate();
    let chunkIndex = 0;
    speaking = true;
    updateControls();
    setStatus("Đang đọc câu trả lời…", "speaking");

    const speakNext = () => {
      if (destroyed || token !== generation || !speaking) return;
      if (chunkIndex >= chunks.length) {
        finish(token);
        return;
      }
      const text = chunks[chunkIndex];
      chunkIndex += 1;
      clearChunkTimer();
      let settled = false;
      const result = adapter.speak({
        language,
        rate,
        text,
        onEnd: () => {
          if (settled) return;
          settled = true;
          clearChunkTimer();
          speakNext();
        },
        onError: (reason) => {
          if (settled) return;
          settled = true;
          fail(token, reason);
        },
      });
      if (result?.started !== true) {
        settled = true;
        fail(token, result?.reason);
        return;
      }
      if (!settled && token === generation && speaking) {
        chunkTimer = setTimeoutFn(() => {
          chunkTimer = null;
          if (settled) return;
          settled = true;
          fail(token, "timeout");
        }, effectiveChunkTimeoutMilliseconds);
      }
    };
    speakNext();
    return speaking;
  }

  function speakMessage(
    value,
    {
      language = "vi-VN",
      purpose = DEFAULT_MESSAGE_PURPOSE,
    } = {},
  ) {
    const preparedMessage = prepareSpeechOutputText(value);
    const resolvedLanguage = normalizeSpeechOutputLanguage(
      language,
      "vi-VN",
    );
    const resolvedPurpose = normalizedPurpose(purpose);

    if (destroyed) {
      return Promise.resolve(
        Object.freeze({ spoken: false, reason: "destroyed" }),
      );
    }
    if (preparedMessage.chunks.length === 0) {
      return Promise.resolve(
        Object.freeze({ spoken: false, reason: "empty" }),
      );
    }
    if (documentRef?.hidden === true) {
      setStatus(
        "Hãy mở dashboard trước khi phát lời thoại.",
        "warning",
      );
      return Promise.resolve(
        Object.freeze({ spoken: false, reason: "hidden" }),
      );
    }
    if (
      !adapter.supported ||
      !adapter.hasLocalVoice(resolvedLanguage)
    ) {
      setStatus(
        `Chưa tìm thấy giọng ${languageLabel(resolvedLanguage)} local trên máy.`,
        "warning",
      );
      return Promise.resolve(
        Object.freeze({
          spoken: false,
          reason: "local_voice_unavailable",
        }),
      );
    }

    try {
      if (onBeforeStart({ purpose: resolvedPurpose }) === false) {
        setStatus(
          "Microphone đang được một chức năng khác sử dụng; chưa phát lời thoại.",
          "warning",
        );
        return Promise.resolve(
          Object.freeze({ spoken: false, reason: "handoff_refused" }),
        );
      }
    } catch (_) {
      setStatus(
        "Không thể chuyển an toàn từ microphone sang giọng đọc.",
        "error",
      );
      return Promise.resolve(
        Object.freeze({ spoken: false, reason: "handoff_failed" }),
      );
    }

    if (speaking) stop("", "cancelled");
    adapter.cancel();
    generation += 1;
    const token = generation;
    const chunks = preparedMessage.chunks;
    const rate = selectedRate();
    let chunkIndex = 0;
    speaking = true;
    updateControls();
    setStatus("Đang phát lời thoại của trợ lý…", "speaking");

    return new Promise((resolve) => {
      messageCompletion = resolve;

      const finishMessage = () => {
        if (destroyed || token !== generation || !speaking) return;
        clearChunkTimer();
        speaking = false;
        updateControls();
        setStatus("Đã đọc xong lời thoại.");
        settleMessage({ spoken: true });
      };

      const failMessage = (reason = "synthesis_failed") => {
        if (destroyed || token !== generation || !speaking) return;
        clearChunkTimer();
        generation += 1;
        speaking = false;
        adapter.cancel();
        updateControls();
        const boundedReason = boundedFailureReason(reason);
        setStatus(
          boundedReason === "local_voice_unavailable"
            ? `Không còn giọng ${languageLabel(resolvedLanguage)} local khả dụng.`
            : "Không thể phát lời thoại bằng giọng local.",
          "error",
        );
        settleMessage({ spoken: false, reason: boundedReason });
      };

      const speakNext = () => {
        if (destroyed || token !== generation || !speaking) return;
        if (chunkIndex >= chunks.length) {
          finishMessage();
          return;
        }
        const text = chunks[chunkIndex];
        chunkIndex += 1;
        clearChunkTimer();
        let settled = false;
        const result = adapter.speak({
          language: resolvedLanguage,
          rate,
          text,
          onEnd: () => {
            if (settled) return;
            settled = true;
            clearChunkTimer();
            speakNext();
          },
          onError: (reason) => {
            if (settled) return;
            settled = true;
            failMessage(reason);
          },
        });
        if (result?.started !== true) {
          settled = true;
          failMessage(result?.reason);
          return;
        }
        if (!settled && token === generation && speaking) {
          chunkTimer = setTimeoutFn(() => {
            chunkTimer = null;
            if (settled) return;
            settled = true;
            if (
              destroyed ||
              token !== generation ||
              !speaking
            ) {
              return;
            }
            generation += 1;
            speaking = false;
            adapter.cancel();
            updateControls();
            setStatus(
              "Giọng đọc không phản hồi; đã dừng để tránh treo dashboard.",
              "error",
            );
            settleMessage({ spoken: false, reason: "timeout" });
          }, effectiveChunkTimeoutMilliseconds);
        }
      };

      speakNext();
    });
  }

  function stop(
    message = "Đã dừng đọc câu trả lời.",
    reason = "cancelled",
  ) {
    const wasSpeaking = speaking;
    clearChunkTimer();
    generation += 1;
    speaking = false;
    adapter.cancel();
    updateControls();
    settleMessage({ spoken: false, reason });
    if (message && wasSpeaking) setStatus(message, "warning");
    return wasSpeaking;
  }

  function setResponse(value, { allowAutoRead = true } = {}) {
    stop("");
    preparedResponse = prepareSpeechOutputText(value);
    updateControls();
    if (preparedResponse.chunks.length === 0) {
      announceAvailability();
      return false;
    }
    if (!localVoiceAvailable()) {
      announceAvailability();
      return false;
    }
    setStatus(
      preparedResponse.truncated
        ? "Câu trả lời dài; nút Đọc sẽ phát tối đa 6.000 ký tự đầu."
        : "Câu trả lời đã sẵn sàng để đọc.",
    );
    if (allowAutoRead && autoReadControl?.checked === true) {
      return speakPreparedResponse();
    }
    return true;
  }

  function handleConfigurationChange() {
    stop("");
    announceAvailability({ preserveResponseNotice: true });
    if (preparedResponse.chunks.length > 0 && localVoiceAvailable()) {
      setStatus(
        preparedResponse.truncated
          ? "Câu trả lời dài; nút Đọc sẽ phát tối đa 6.000 ký tự đầu."
          : "Câu trả lời đã sẵn sàng để đọc.",
      );
    }
  }

  function handleVisibilityChange() {
    if (documentRef?.hidden === true) {
      stop("Đã dừng đọc vì dashboard không còn hiển thị.", "hidden");
    }
  }

  function handleStopClick() {
    stop();
  }

  function handlePageHide() {
    stop("", "hidden");
  }

  function initialize() {
    if (initialized || destroyed) return adapter.supported;
    initialized = true;
    if (autoReadControl) autoReadControl.checked = false;
    readButton?.addEventListener?.("click", speakPreparedResponse);
    stopButton?.addEventListener?.("click", handleStopClick);
    chatListen?.addEventListener?.("click", speakPreparedResponse);
    chatStop?.addEventListener?.("click", handleStopClick);
    languageControl?.addEventListener?.("change", handleConfigurationChange);
    inputLanguageControl?.addEventListener?.(
      "change",
      handleConfigurationChange,
    );
    rateControl?.addEventListener?.("change", handleConfigurationChange);
    documentRef?.addEventListener?.("visibilitychange", handleVisibilityChange);
    windowRef?.addEventListener?.("pagehide", handlePageHide);
    unsubscribeVoices = adapter.subscribeVoicesChanged(() => {
      announceAvailability({ preserveResponseNotice: true });
    });
    announceAvailability();
    return adapter.supported;
  }

  function destroy() {
    if (destroyed) return;
    stop("", "destroyed");
    destroyed = true;
    unsubscribeVoices();
    readButton?.removeEventListener?.("click", speakPreparedResponse);
    stopButton?.removeEventListener?.("click", handleStopClick);
    chatListen?.removeEventListener?.("click", speakPreparedResponse);
    chatStop?.removeEventListener?.("click", handleStopClick);
    languageControl?.removeEventListener?.(
      "change",
      handleConfigurationChange,
    );
    inputLanguageControl?.removeEventListener?.(
      "change",
      handleConfigurationChange,
    );
    rateControl?.removeEventListener?.("change", handleConfigurationChange);
    documentRef?.removeEventListener?.(
      "visibilitychange",
      handleVisibilityChange,
    );
    windowRef?.removeEventListener?.("pagehide", handlePageHide);
    preparedResponse = prepareSpeechOutputText("");
    updateControls();
  }

  return Object.freeze({
    destroy,
    initialize,
    isSpeaking: () => speaking,
    setResponse,
    speak: speakPreparedResponse,
    speakMessage,
    stop,
  });
}

export function initializeSpeechOutput(options = {}) {
  const controller = createSpeechOutputController(options);
  controller.initialize();
  return controller;
}
