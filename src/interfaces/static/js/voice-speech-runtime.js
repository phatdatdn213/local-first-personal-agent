const DEFAULT_LOADERS = Object.freeze({
  execution: () => import("./voice-command-execution.js?v=20260815-voice-settings-1"),
  input: () => import("./speech-input.js?v=20260815-voice-settings-1"),
  output: () => import("./speech-output.js?v=20260815-voice-settings-1"),
  requests: () => import("./voice-command-requests.js?v=20260815-voice-settings-1"),
  voice: () => import("./voice-command-controller.js?v=20260815-voice-settings-1"),
});

function frozenStatus(state, capabilities = {}) {
  return Object.freeze({
    speechInput: capabilities.speechInput === true,
    speechOutput: capabilities.speechOutput === true,
    state,
    voiceCommand: capabilities.voiceCommand === true,
  });
}

export function createOptionalVoiceSpeechRuntime({
  focusStarter = () => ({ started: false, reason: "not_initialized" }),
  loaders = DEFAULT_LOADERS,
  navigate = () => false,
  prefillResearchDraft = () => ({ prepared: false }),
  queueAgentCommand = async () => ({ submitted: false }),
} = {}) {
  let generation = 0;
  let initializePromise = null;
  let latestResponse = "";
  let speechInputController = null;
  let speechOutputController = null;
  let status = frozenStatus("disabled");
  let voiceController = null;
  const subscribers = new Set();

  function publish(nextStatus) {
    status = nextStatus;
    for (const subscriber of subscribers) subscriber(status);
  }

  function setSafeStatus(id, message) {
    const node = globalThis.document?.getElementById?.(id);
    if (!node) return;
    node.textContent = message;
    node.dataset.kind = "warning";
  }

  async function initializeControllers(revision) {
    publish(frozenStatus("initializing"));
    const capabilities = {};

    try {
      const outputModule = await loaders.output();
      if (revision !== generation) return status;
      speechOutputController = outputModule.initializeSpeechOutput({
        onBeforeStart({ purpose } = {}) {
          speechInputController?.abort("");
          if (purpose !== "voice_dialogue") {
            voiceController?.disable("Đã tắt nghe lệnh trong khi đọc câu trả lời.");
          }
          return true;
        },
      });
      capabilities.speechOutput = speechOutputController !== null;
      if (latestResponse) {
        speechOutputController?.setResponse(latestResponse, {
          allowAutoRead: false,
        });
      }
    } catch (_) {
      setSafeStatus(
        "speechOutputStatus",
        "Đọc câu trả lời tạm không khả dụng; dashboard vẫn hoạt động.",
      );
    }
    if (revision !== generation) return status;

    try {
      const inputModule = await loaders.input();
      if (revision !== generation) return status;
      speechInputController = inputModule.initializeSpeechInput({
        onBeforeStart() {
          speechOutputController?.stop("Đã dừng đọc để sử dụng microphone.");
          voiceController?.disable("Đã tắt nghe lệnh để nhập giọng nói vào ô này.");
        },
      });
      capabilities.speechInput = speechInputController !== null;
    } catch (_) {
      setSafeStatus(
        "speechInputStatus",
        "Nhập bằng giọng nói tạm không khả dụng; dashboard vẫn hoạt động.",
      );
    }
    if (revision !== generation) return status;

    try {
      const [executionModule, requestsModule, voiceModule] = await Promise.all([
        loaders.execution(),
        loaders.requests(),
        loaders.voice(),
      ]);
      if (revision !== generation) return status;
      const executeCommand = executionModule.createVoiceCommandExecutor({
        navigate,
        prefillResearchDraft,
        stageCalendarEvent: (request) =>
          queueAgentCommand(
            requestsModule.buildVoiceCalendarRequest(request),
            { voice: true },
          ),
        stageTodo: (request) =>
          queueAgentCommand(
            requestsModule.buildVoiceTodoRequest(request),
            { voice: true },
          ),
        startFocus: focusStarter,
      });
      voiceController = voiceModule.initializeVoiceCommand({
        cancelSpeech() {
          speechOutputController?.stop("");
        },
        executeCommand,
        onBeforeStart() {
          speechOutputController?.stop("Đã dừng đọc để sử dụng microphone.");
          speechInputController?.abort("");
        },
        speakMessage(message, options) {
          return speechOutputController?.speakMessage(message, options) ??
            Promise.resolve({
              reason: "local_voice_unavailable",
              spoken: false,
            });
        },
      });
      capabilities.voiceCommand = voiceController !== null;
    } catch (_) {
      setSafeStatus(
        "voiceCommandStatus",
        "Lệnh giọng nói tạm không khả dụng; dashboard vẫn hoạt động.",
      );
    }

    if (revision !== generation) return status;
    const availableCount = Object.values(capabilities).filter(Boolean).length;
    publish(
      frozenStatus(availableCount === 3 ? "ready" : "partial", capabilities),
    );
    if (revision === generation) initializePromise = null;
    return status;
  }

  function initialize() {
    if (status.state === "ready" || status.state === "partial") {
      return Promise.resolve(status);
    }
    if (!initializePromise) {
      const revision = ++generation;
      initializePromise = initializeControllers(revision);
    }
    return initializePromise;
  }

  function destroy() {
    generation += 1;
    voiceController?.destroy();
    speechInputController?.destroy();
    speechOutputController?.destroy();
    voiceController = null;
    speechInputController = null;
    speechOutputController = null;
    initializePromise = null;
    publish(frozenStatus("disabled"));
  }

  return Object.freeze({
    destroy,
    getStatus: () => status,
    initialize,
    setResponse(value) {
      latestResponse = String(value ?? "");
      speechOutputController?.setResponse(latestResponse);
    },
    subscribeStatus(subscriber) {
      subscribers.add(subscriber);
      subscriber(status);
      return () => subscribers.delete(subscriber);
    },
  });
}
