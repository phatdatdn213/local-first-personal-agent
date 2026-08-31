import {
  collectSpeechRecognitionResults,
  speechInputErrorMessage,
} from "./speech-input-state.js";
import {
  createOnDeviceSpeechRecognitionAdapter,
} from "./speech-recognition-adapter.js";
import {
  parseVoiceCommandBody,
  parseVoiceCommandTranscript,
} from "./voice-command-parser.js";
import {
  parseVoiceApprovalReply,
  parseVoiceContinuationReply,
} from "./voice-dialogue-parser.js";
import {
  DIALOGUE_PHASES,
  normalizeVoiceCommandResult,
  safeVoiceSpokenMessage,
  voiceDialogueListeningStatus,
} from "./voice-command-dialogue.js";
import {
  createVoiceCommandLifecycle,
} from "./voice-command-lifecycle.js";
import { VOICE_COMMAND_LIMITS } from "./voice-command-registry.js";
import {
  createVoiceCommandRestartPolicy,
} from "./voice-command-restart-policy.js";

const COMMAND_LANGUAGE = "vi-VN";
const LISTENING_DURATION_MILLISECONDS = 15 * 60 * 1_000;
const MAX_COMMANDS_PER_ACTIVATION = 20;
const MAX_RESTART_DELAY_MILLISECONDS = 8_000;
const MAX_SESSION_STARTS_PER_ACTIVATION = 120;
const RESTART_DELAY_MILLISECONDS = 500;
const DIALOGUE_REPLY_MILLISECONDS = 12_000;
const SPEECH_COOLDOWN_MILLISECONDS = 500;

function setBooleanProperty(node, property, value) {
  const next = value === true;
  if (node[property] !== next) node[property] = next;
}

function setTextContent(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

export function createVoiceCommandController({
  adapter = null,
  cancelSpeech = () => {},
  clearTimeoutFn = globalThis.clearTimeout,
  dialogueReplyMilliseconds = DIALOGUE_REPLY_MILLISECONDS,
  documentRef = globalThis.document,
  executeCommand = async () => ({
    ok: false,
    message: "Lệnh giọng nói chưa được nối với dashboard.",
  }),
  listeningDurationMilliseconds = LISTENING_DURATION_MILLISECONDS,
  maxCommandsPerActivation = MAX_COMMANDS_PER_ACTIVATION,
  maxRestartDelayMilliseconds = MAX_RESTART_DELAY_MILLISECONDS,
  maxSessionStartsPerActivation = MAX_SESSION_STARTS_PER_ACTIVATION,
  nowFn = Date.now,
  onBeforeStart = () => {},
  restartDelayMilliseconds = RESTART_DELAY_MILLISECONDS,
  setTimeoutFn = globalThis.setTimeout,
  speakMessage = async () => ({ spoken: true }),
  speechCooldownMilliseconds = SPEECH_COOLDOWN_MILLISECONDS,
  wakeWindowMilliseconds =
    VOICE_COMMAND_LIMITS.wakeWindowMilliseconds,
  windowRef = globalThis.window,
} = {}) {
  const recognitionAdapter =
    adapter ?? createOnDeviceSpeechRecognitionAdapter(windowRef);
  const lifecycle = createVoiceCommandLifecycle();
  const restartPolicy = createVoiceCommandRestartPolicy({
    listeningDurationMilliseconds,
    maxRestartDelayMilliseconds,
    maxSessionStartsPerActivation,
    nowFn,
    restartDelayMilliseconds,
  });
  let active = null;
  let availability = "checking";
  let availabilityRevision = 0;
  let awaitingCommand = false;
  let commandCount = 0;
  let deadlineTimer = null;
  let dialogueContext = null;
  let dialoguePhase = DIALOGUE_PHASES.none;
  let dialogueRevision = 0;
  let dialogueTimer = null;
  let enabled = false;
  let generation = 0;
  let processing = false;
  let restartTimer = null;
  let sessionRevision = 0;
  let speakingDialogue = false;
  let speechCooldownTimer = null;
  let wakeTimer = null;

  const button = () =>
    documentRef?.getElementById?.("voiceCommandToggleButton");
  const status = () =>
    documentRef?.getElementById?.("voiceCommandStatus");

  function setStatus(message, kind = "info") {
    const node = status();
    if (!node) return;
    setTextContent(node, message);
    if (node.dataset.kind !== kind) node.dataset.kind = kind;
  }

  function syncButton() {
    const control = button();
    if (!control) return;
    const unavailable = ["checking", "downloading", "unsupported"].includes(
      availability,
    );
    setBooleanProperty(control, "disabled", !enabled && unavailable);
    control.setAttribute("aria-pressed", String(enabled));
    control.classList.toggle("is-listening", enabled);
    setTextContent(
      control,
      enabled
        ? "Tắt nghe lệnh"
        : availability === "available"
          ? "Bật nghe lệnh"
          : "Kiểm tra lệnh giọng nói",
    );
  }

  function clearRestartTimer() {
    if (restartTimer === null) return;
    clearTimeoutFn(restartTimer);
    restartTimer = null;
  }

  function clearDeadlineTimer() {
    if (deadlineTimer === null) return;
    clearTimeoutFn(deadlineTimer);
    deadlineTimer = null;
  }

  function clearWakeTimer() {
    if (wakeTimer === null) return;
    clearTimeoutFn(wakeTimer);
    wakeTimer = null;
  }

  function clearDialogueTimer() {
    if (dialogueTimer === null) return;
    clearTimeoutFn(dialogueTimer);
    dialogueTimer = null;
  }

  function clearSpeechCooldownTimer() {
    if (speechCooldownTimer === null) return;
    clearTimeoutFn(speechCooldownTimer);
    speechCooldownTimer = null;
  }

  function disarmWakeWindow() {
    awaitingCommand = false;
    clearWakeTimer();
  }

  function clearDialogueState() {
    dialogueRevision += 1;
    dialoguePhase = DIALOGUE_PHASES.none;
    dialogueContext = null;
    clearDialogueTimer();
    clearSpeechCooldownTimer();
  }

  function releaseSession(current) {
    if (active?.revision !== current.revision) return false;
    active = null;
    current.session?.abort();
    return true;
  }

  function disable(message = "Đã tắt chế độ nghe lệnh.", kind = "info") {
    const wasActive =
      enabled ||
      active !== null ||
      processing ||
      dialoguePhase !== DIALOGUE_PHASES.none ||
      speakingDialogue;
    const shouldCancelSpeech = speakingDialogue;
    enabled = false;
    processing = false;
    speakingDialogue = false;
    generation += 1;
    clearDeadlineTimer();
    clearRestartTimer();
    disarmWakeWindow();
    clearDialogueState();
    if (active !== null) {
      const current = active;
      active = null;
      current.session?.abort();
    }
    if (shouldCancelSpeech) {
      try {
        cancelSpeech();
      } catch (_) {
        // A failed best-effort cancellation must not re-enable recognition.
      }
    }
    syncButton();
    restartPolicy.deactivate();
    if (message && wasActive) setStatus(message, kind);
    return wasActive;
  }

  function renderAvailability() {
    const messages = {
      available:
        "Sẵn sàng bằng Tiếng Việt. Mỗi lần bật tự tắt sau 15 phút.",
      checking: "Đang kiểm tra lệnh giọng nói trên thiết bị…",
      downloadable:
        "Chuyển Ngôn ngữ nhập liệu sang Tiếng Việt, tải gói rồi kiểm tra lại.",
      downloading: "Gói Tiếng Việt đang được trình duyệt tải xuống…",
      unavailable:
        "Nhận dạng Tiếng Việt trên thiết bị chưa sẵn sàng; hãy kiểm tra lại sau khi cài gói.",
      unsupported:
        "Trình duyệt chưa hỗ trợ lệnh giọng nói on-device có thể kiểm chứng.",
    };
    const kind = availability === "available"
      ? "success"
      : availability === "checking" || availability === "downloading"
        ? "info"
        : "warning";
    setStatus(messages[availability] ?? messages.unavailable, kind);
    syncButton();
  }

  async function refreshAvailability() {
    const revision = ++availabilityRevision;
    availability = recognitionAdapter.supported
      ? "checking"
      : "unsupported";
    renderAvailability();
    if (!recognitionAdapter.supported) return availability;
    let next = "unavailable";
    try {
      next = await recognitionAdapter.availability(COMMAND_LANGUAGE);
    } catch (_) {
      next = "unavailable";
    }
    if (revision !== availabilityRevision) return availability;
    availability = next;
    renderAvailability();
    return availability;
  }

  function listeningBudgetAvailable() {
    const budget = restartPolicy.availability();
    if (budget.allowed) return true;
    if (budget.reason === "deadline") {
      disable("Đã tự tắt nghe lệnh sau 15 phút.");
      return false;
    }
    if (budget.reason === "session_quota") {
      disable(
        "Đã tự tắt để tránh khởi động microphone quá nhiều lần.",
        "warning",
      );
    }
    return false;
  }

  function nextRestartDelay() {
    return restartPolicy.nextDelay();
  }

  function scheduleStart(delay = null) {
    clearRestartTimer();
    if (
      processing ||
      active !== null ||
      !listeningBudgetAvailable()
    ) {
      return false;
    }
    const expectedGeneration = generation;
    const requestedDelay = delay === null ? nextRestartDelay() : delay;
    restartTimer = setTimeoutFn(() => {
      restartTimer = null;
      if (
        expectedGeneration !== generation ||
        !enabled ||
        processing ||
        active !== null
      ) {
        return;
      }
      if (!listeningBudgetAvailable()) return;
      startSession();
    }, Math.max(0, Number(requestedDelay) || 0));
    return true;
  }

  function armWakeWindow() {
    clearDialogueState();
    disarmWakeWindow();
    awaitingCommand = true;
    const expectedGeneration = generation;
    wakeTimer = setTimeoutFn(() => {
      wakeTimer = null;
      if (expectedGeneration !== generation || !enabled) return;
      awaitingCommand = false;
      setStatus(
        "Đã hết thời gian chờ lệnh. Hãy bắt đầu lại bằng “Trợ lý”.",
        "info",
      );
    }, wakeWindowMilliseconds);
  }

  function dialogueListeningStatus() {
    return voiceDialogueListeningStatus(dialoguePhase, awaitingCommand);
  }

  function armDialogue(phase, context) {
    clearDialogueTimer();
    dialogueRevision += 1;
    const revision = dialogueRevision;
    dialoguePhase = phase;
    dialogueContext = context;
    processing = false;
    const expectedGeneration = generation;
    dialogueTimer = setTimeoutFn(() => {
      dialogueTimer = null;
      if (
        expectedGeneration !== generation ||
        revision !== dialogueRevision ||
        !enabled
      ) {
        return;
      }
      const timedOutPhase = dialoguePhase;
      clearDialogueState();
      disable(
        timedOutPhase === DIALOGUE_PHASES.approval
          ? "Đã hết thời gian chờ trả lời. Hành động vẫn chờ bạn kiểm tra trên màn hình."
          : "Đã hết thời gian chờ; chế độ nghe lệnh đã dừng.",
        "warning",
      );
    }, dialogueReplyMilliseconds);
    setStatus(dialogueListeningStatus(), "listening");
    syncButton();
    scheduleStart(0);
  }

  async function speakAndArm(message, phase, context, kind = "info") {
    disarmWakeWindow();
    clearDialogueState();
    processing = true;
    speakingDialogue = true;
    setStatus(message, kind);
    syncButton();
    const expectedGeneration = generation;
    let outcome;
    try {
      outcome = await speakMessage(message, {
        language: COMMAND_LANGUAGE,
        purpose: "voice_dialogue",
      });
    } catch (_) {
      outcome = { spoken: false, reason: "synthesis_failed" };
    }
    if (expectedGeneration !== generation || !enabled) return;
    speakingDialogue = false;
    if (outcome?.spoken !== true) {
      processing = false;
      disable(
        phase === DIALOGUE_PHASES.approval
          ? "Không thể đọc câu xác nhận. Hành động vẫn chờ bạn kiểm tra trên màn hình."
          : "Không thể phát lời thoại; chế độ nghe lệnh đã dừng.",
        "warning",
      );
      return;
    }
    const cooldownGeneration = generation;
    speechCooldownTimer = setTimeoutFn(() => {
      speechCooldownTimer = null;
      if (cooldownGeneration !== generation || !enabled) return;
      armDialogue(phase, context);
    }, Math.max(0, Number(speechCooldownMilliseconds) || 0));
  }

  async function speakAndStop(message) {
    disarmWakeWindow();
    clearDialogueState();
    processing = true;
    speakingDialogue = true;
    setStatus(message, "info");
    const expectedGeneration = generation;
    try {
      await speakMessage(message, {
        language: COMMAND_LANGUAGE,
        purpose: "voice_dialogue",
      });
    } catch (_) {
      // The conversation still stops when local speech output fails.
    }
    if (expectedGeneration !== generation || !enabled) return;
    speakingDialogue = false;
    processing = false;
    disable("Đã kết thúc hội thoại giọng nói.");
  }

  async function executeParsedCommand(parsed) {
    processing = true;
    commandCount += 1;
    syncButton();
    setStatus("Đang thực hiện lệnh đã nhận…", "info");
    const expectedGeneration = generation;
    let result;
    try {
      result = await executeCommand(parsed);
    } catch (_) {
      result = {
        ok: false,
        message: "Không thể thực hiện lệnh giọng nói.",
      };
    }
    if (expectedGeneration !== generation || !enabled) return;
    processing = false;
    result = normalizeVoiceCommandResult(result);
    if (result.stopListening) {
      disable(result.message || "Đã tắt chế độ nghe lệnh.");
      return;
    }
    if (result.dialogue?.kind === "approval") {
      await speakAndArm(
        result.dialogue.prompt,
        DIALOGUE_PHASES.approval,
        Object.freeze({
          approval: result.dialogue.approval,
          stopAfterResolution:
            commandCount >= maxCommandsPerActivation,
        }),
      );
      return;
    }
    if (commandCount >= maxCommandsPerActivation) {
      disable("Đã tự tắt sau khi xử lý đủ số lệnh cho một lần bật.");
      return;
    }
    const resultMessage = safeVoiceSpokenMessage(
      result.message,
      "Đã xử lý lệnh giọng nói.",
    );
    setStatus(resultMessage, result.ok ? "success" : "warning");
    await speakAndArm(
      `${resultMessage} Bạn muốn tiếp tục chứ?`,
      DIALOGUE_PHASES.continuation,
      null,
      result.ok ? "success" : "warning",
    );
  }

  async function processApprovalReply(transcript) {
    const reply = parseVoiceApprovalReply(transcript);
    if (reply.kind !== "approval_decision") {
      setStatus(
        "Tôi chưa nhận được quyết định. Hãy nói chính xác “Cho phép” hoặc “Từ chối”.",
        "warning",
      );
      scheduleStart(0);
      return;
    }
    const currentDialogue = dialogueContext;
    const approval = currentDialogue?.approval;
    clearDialogueTimer();
    dialoguePhase = DIALOGUE_PHASES.resolving;
    dialogueContext = null;
    processing = true;
    setStatus(
      reply.decision === "reject"
        ? "Đang từ chối hành động…"
        : "Đang thực hiện hành động đã cho phép một lần…",
      "info",
    );
    const expectedGeneration = generation;
    let resolution;
    try {
      resolution = await approval?.decide(reply.decision);
    } catch (_) {
      resolution = { resolved: false, reason: "request_failed" };
    }
    if (expectedGeneration !== generation || !enabled) return;
    processing = false;
    if (resolution?.resolved !== true) {
      disable(
        "Không thể xác nhận chắc chắn kết quả. Hãy tải lại dashboard rồi kiểm tra Hành động và dữ liệu.",
        "warning",
      );
      return;
    }
    const resolutionMessage = safeVoiceSpokenMessage(
      resolution.message,
      reply.decision === "reject"
        ? "Đã từ chối hành động; dữ liệu không bị thay đổi."
        : "Đã xử lý quyết định của bạn. Hãy xem kết quả trên màn hình.",
    );
    if (currentDialogue?.stopAfterResolution === true) {
      await speakAndStop(
        `${resolutionMessage} Tôi sẽ dừng nghe vì đã đạt giới hạn lệnh cho lần bật này.`,
      );
      return;
    }
    await speakAndArm(
      `${resolutionMessage} Bạn muốn tiếp tục chứ?`,
      DIALOGUE_PHASES.continuation,
      null,
    );
  }

  async function processContinuationReply(transcript) {
    const reply = parseVoiceContinuationReply(transcript);
    if (reply.kind !== "continuation") {
      setStatus(
        "Tôi chưa rõ bạn có muốn tiếp tục không. Hãy nói chính xác “Có” hoặc “Không”.",
        "warning",
      );
      scheduleStart(0);
      return;
    }
    clearDialogueState();
    if (!reply.continueListening) {
      await speakAndStop("Được, tôi sẽ dừng nghe.");
      return;
    }
    await speakAndArm(
      "Bạn cần tôi làm gì?",
      DIALOGUE_PHASES.nextCommand,
      null,
    );
  }

  async function processTranscript(current, transcript) {
    if (active?.revision !== current.revision || current.handled) return;
    current.handled = true;
    releaseSession(current);

    if (dialoguePhase === DIALOGUE_PHASES.approval) {
      await processApprovalReply(transcript);
      return;
    }
    if (dialoguePhase === DIALOGUE_PHASES.continuation) {
      await processContinuationReply(transcript);
      return;
    }
    if (dialoguePhase === DIALOGUE_PHASES.nextCommand) {
      const parsedFollowup = parseVoiceCommandBody(transcript);
      if (parsedFollowup.kind !== "command") {
        setStatus(
          "Lệnh tiếp theo chưa được hỗ trợ; hãy thử lại bằng một lệnh có trong danh sách.",
          "warning",
        );
        scheduleStart(0);
        return;
      }
      clearDialogueState();
      await executeParsedCommand(parsedFollowup);
      return;
    }

    const wakeWasArmed = awaitingCommand;
    let parsed = parseVoiceCommandTranscript(transcript);
    if (wakeWasArmed && parsed.kind === "ignored") {
      parsed = parseVoiceCommandBody(transcript);
    }

    if (parsed.kind === "ignored") {
      setStatus(
        "Không có từ kích hoạt; nội dung vừa nghe đã được bỏ qua.",
        "info",
      );
      scheduleStart();
      return;
    }

    if (parsed.kind === "wake_only") {
      armWakeWindow();
      setStatus(
        "Tôi đang nghe lệnh… Hãy nói trong 8 giây tới.",
        "listening",
      );
      scheduleStart(0);
      return;
    }

    disarmWakeWindow();
    if (parsed.kind === "unrecognized") {
      setStatus(
        "Lệnh chưa được hỗ trợ; không có hành động nào được thực hiện.",
        "warning",
      );
      scheduleStart();
      return;
    }

    await executeParsedCommand(parsed);
  }

  function startSession() {
    if (
      !enabled ||
      processing ||
      active !== null ||
      documentRef?.hidden === true
    ) {
      if (documentRef?.hidden === true) {
        disable("Đã tắt nghe khi dashboard không còn hiển thị.");
      }
      return false;
    }
    if (!listeningBudgetAvailable()) return false;
    restartPolicy.noteSessionStart();
    const revision = ++sessionRevision;
    const current = {
      handled: false,
      revision,
      session: null,
    };
    let session;
    try {
      session = recognitionAdapter.createSession({
        language: COMMAND_LANGUAGE,
        onEnd() {
          if (active?.revision !== revision) return;
          active = null;
          if (!enabled || processing) return;
          if (!current.handled) restartPolicy.noteEmptySession();
          scheduleStart();
        },
        onError(code) {
          const errorCode = String(code || "");
          if (
            active?.revision !== revision ||
            errorCode === "aborted"
          ) {
            return;
          }
          if (errorCode === "no-speech") {
            releaseSession(current);
            restartPolicy.noteEmptySession();
            setStatus(dialogueListeningStatus(), "listening");
            scheduleStart();
            return;
          }
          disable(speechInputErrorMessage(errorCode), "error");
        },
        onResult(results) {
          if (active?.revision !== revision || current.handled) return;
          const collected = collectSpeechRecognitionResults(results);
          if (!collected.finalTranscript || collected.hasInterim) return;
          restartPolicy.noteTranscript();
          void processTranscript(current, collected.finalTranscript);
        },
        onStart() {
          if (active?.revision !== revision) return;
          setStatus(dialogueListeningStatus(), "listening");
        },
      });
    } catch (_) {
      session = null;
    }
    if (
      !session ||
      typeof session.start !== "function" ||
      typeof session.abort !== "function"
    ) {
      disable("Không thể khởi tạo lệnh giọng nói trên thiết bị.", "error");
      return false;
    }
    current.session = session;
    active = current;
    let started = false;
    try {
      started = session.start();
    } catch (_) {
      started = false;
    }
    if (!started) {
      active = null;
      disable(
        "Không thể bắt đầu microphone. Hãy kiểm tra quyền của trình duyệt.",
        "error",
      );
      return false;
    }
    syncButton();
    return true;
  }

  function enable() {
    if (enabled) return true;
    if (availability !== "available") {
      void refreshAvailability();
      return false;
    }
    if (documentRef?.hidden === true) {
      setStatus("Hãy mở dashboard trước khi bật nghe lệnh.", "warning");
      return false;
    }
    try {
      if (onBeforeStart() === false) {
        setStatus("Microphone đang được một chức năng khác sử dụng.", "warning");
        return false;
      }
    } catch (_) {
      setStatus("Không thể chuyển microphone sang chế độ nghe lệnh.", "error");
      return false;
    }
    generation += 1;
    enabled = true;
    commandCount = 0;
    restartPolicy.activate();
    processing = false;
    speakingDialogue = false;
    disarmWakeWindow();
    clearDialogueState();
    const expectedGeneration = generation;
    deadlineTimer = setTimeoutFn(() => {
      deadlineTimer = null;
      if (expectedGeneration !== generation || !enabled) return;
      disable("Đã tự tắt nghe lệnh sau 15 phút.");
    }, listeningDurationMilliseconds);
    syncButton();
    setStatus(
      "Đang bật microphone trong tối đa 15 phút; hãy bắt đầu bằng “Trợ lý”.",
      "listening",
    );
    return startSession();
  }

  function handleToggle() {
    if (enabled) {
      disable();
      return;
    }
    enable();
  }

  function handleVisibilityChange() {
    if (documentRef.hidden) {
      disable("Đã tắt nghe khi dashboard không còn hiển thị.");
    }
  }

  function handlePageHide() {
    disable("");
  }

  function handlePageShow(event) {
    if (event?.persisted) {
      disable("");
      setStatus("Chế độ nghe đã tắt sau khi dashboard được khôi phục.");
    }
  }

  function initialize() {
    if (!button() || !status()) return false;
    if (!lifecycle.initialize((listen) => {
      listen(button(), "click", handleToggle);
      listen(documentRef, "visibilitychange", handleVisibilityChange);
      listen(windowRef, "pagehide", handlePageHide);
      listen(windowRef, "pageshow", handlePageShow);
    })) return false;
    syncButton();
    void refreshAvailability();
    return true;
  }

  function destroy() {
    lifecycle.destroy(() => {
      disable("");
      availabilityRevision += 1;
    });
  }

  return Object.freeze({
    destroy,
    disable,
    enable,
    initialize,
    refreshAvailability,
  });
}

let defaultController = null;

export function initializeVoiceCommand(options = {}) {
  defaultController?.destroy();
  defaultController = createVoiceCommandController(options);
  return defaultController.initialize() ? defaultController : null;
}
