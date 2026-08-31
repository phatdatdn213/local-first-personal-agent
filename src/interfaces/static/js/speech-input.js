import {
  collectSpeechRecognitionResults,
  insertSpeechTranscript,
  isSpeechInputDecoratable,
  isSpeechInputEligible,
  normalizeSpeechInputLanguage,
  speechInputErrorMessage,
} from "./speech-input-state.js";
import {
  createOnDeviceSpeechRecognitionAdapter,
} from "./speech-recognition-adapter.js";
import { DASHBOARD_PANEL_CHANGE_EVENT } from "./navigation.js";

const SPEECH_CONTROL_SELECTOR = '[data-speech-input="true"]';

function setBooleanProperty(node, property, value) {
  const next = value === true;
  if (node[property] !== next) node[property] = next;
}

function setTextContent(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function inputLabel(control) {
  const ariaLabel = String(control.getAttribute?.("aria-label") || "").trim();
  if (ariaLabel) return ariaLabel;
  const label = Array.from(control.labels ?? [])
    .map((item) => String(item?.textContent || "").trim())
    .find(Boolean);
  return label || String(control.placeholder || control.id || "ô nhập liệu");
}

function controlIsConnected(control, documentRef) {
  if (typeof control?.isConnected === "boolean") return control.isConnected;
  return typeof documentRef?.contains === "function"
    ? documentRef.contains(control)
    : true;
}

function dispatchInputEvent(control, windowRef) {
  const EventClass = windowRef?.Event ?? globalThis.Event;
  if (typeof EventClass !== "function") return false;
  control.dispatchEvent(new EventClass("input", { bubbles: true }));
  return true;
}

function controlsInside(root) {
  const controls = [];
  if (root?.matches?.(SPEECH_CONTROL_SELECTOR)) controls.push(root);
  if (typeof root?.querySelectorAll === "function") {
    controls.push(...root.querySelectorAll(SPEECH_CONTROL_SELECTOR));
  }
  return controls;
}

export function createSpeechInputController({
  adapter = createOnDeviceSpeechRecognitionAdapter(globalThis),
  documentRef = document,
  windowRef = window,
  MutationObserverClass = windowRef?.MutationObserver,
  onBeforeStart = () => {},
} = {}) {
  const decoratedControls = new Set();
  let active = null;
  let availability = "checking";
  let availabilityRevision = 0;
  let initialized = false;
  let observer = null;
  let sessionRevision = 0;

  const status = () => documentRef.getElementById("speechInputStatus");
  const languageControl = () =>
    documentRef.getElementById("speechInputLanguage");
  const installButton = () =>
    documentRef.getElementById("installSpeechLanguageButton");
  const stopButton = () =>
    documentRef.getElementById("stopSpeechInputButton");

  function setStatus(message, kind = "info") {
    const node = status();
    if (!node) return;
    setTextContent(node, message);
    if (node.dataset.kind !== kind) node.dataset.kind = kind;
  }

  function language() {
    return normalizeSpeechInputLanguage(languageControl()?.value);
  }

  function syncDecoratedControl(entry) {
    const listening = active?.control === entry.control;
    const disabled =
      !listening &&
      (availability !== "available" ||
        !isSpeechInputEligible(entry.control));
    setBooleanProperty(entry.button, "disabled", disabled);
    setTextContent(entry.button, listening ? "Dừng" : "Nói");
    entry.button.classList.toggle("is-listening", listening);
    entry.button.setAttribute("aria-pressed", String(listening));
    entry.button.setAttribute(
      "aria-label",
      listening
        ? `Dừng nhập bằng giọng nói cho ${entry.label}`
        : `Bắt đầu nhập bằng giọng nói cho ${entry.label}`,
    );
  }

  function syncControls() {
    for (const entry of [...decoratedControls]) {
      if (!controlIsConnected(entry.control, documentRef)) {
        decoratedControls.delete(entry);
        continue;
      }
      syncDecoratedControl(entry);
    }
    const stop = stopButton();
    if (stop) setBooleanProperty(stop, "hidden", active === null);
  }

  function cleanupActive(revision, message, kind = "info") {
    if (active?.revision !== revision) return false;
    active = null;
    syncControls();
    if (message) setStatus(message, kind);
    return true;
  }

  function abortActive(message = "Đã dừng nhập bằng giọng nói.") {
    if (active === null) return false;
    const current = active;
    sessionRevision += 1;
    active = null;
    current.session.abort();
    syncControls();
    if (message) setStatus(message);
    return true;
  }

  function stopActive() {
    if (active === null) return false;
    setStatus("Đang hoàn tất phần giọng nói vừa nhận…");
    active.session.stop();
    return true;
  }

  function commitFinalTranscript(current, results) {
    if (active?.revision !== current.revision) return;
    if (
      !controlIsConnected(current.control, documentRef) ||
      !isSpeechInputEligible(current.control)
    ) {
      abortActive("Đã dừng microphone vì ô nhập liệu không còn khả dụng.");
      return;
    }
    const collected = collectSpeechRecognitionResults(results);
    if (collected.finalTranscript === current.finalTranscript) return;
    if (current.control.value !== current.lastAppliedValue) {
      abortActive(
        "Đã dừng microphone vì nội dung được sửa bằng tay.",
      );
      return;
    }
    const insertion = insertSpeechTranscript({
      value: current.baseValue,
      selectionStart: current.selectionStart,
      selectionEnd: current.selectionEnd,
      transcript: collected.finalTranscript,
      maxLength: current.control.maxLength,
    });
    current.finalTranscript = collected.finalTranscript;
    if (!insertion.changed) {
      if (insertion.truncated) {
        setStatus("Ô nhập liệu đã đạt giới hạn ký tự.", "warning");
      }
      return;
    }
    current.writing = true;
    current.control.value = insertion.value;
    current.lastAppliedValue = insertion.value;
    if (typeof current.control.setSelectionRange === "function") {
      current.control.setSelectionRange(insertion.caret, insertion.caret);
    }
    dispatchInputEvent(current.control, windowRef);
    current.writing = false;
    setStatus(
      insertion.truncated
        ? "Đã nhập phần nghe được tới giới hạn ký tự."
        : "Đã thêm phần giọng nói. Bạn hãy đọc lại trước khi gửi hoặc lưu.",
      insertion.truncated ? "warning" : "success",
    );
  }

  function startFor(entry) {
    if (
      availability !== "available" ||
      !isSpeechInputEligible(entry.control)
    ) {
      setStatus(
        "Ô này chưa thể dùng nhận dạng giọng nói trên thiết bị.",
        "warning",
      );
      return false;
    }
    if (active?.control === entry.control) return stopActive();
    if (active !== null) abortActive("");
    try {
      if (onBeforeStart() === false) {
        setStatus(
          "Microphone đang được một chức năng khác sử dụng.",
          "warning",
        );
        return false;
      }
    } catch (_) {
      setStatus("Không thể chuyển microphone sang ô nhập liệu.", "error");
      return false;
    }

    const revision = ++sessionRevision;
    const current = {
      baseValue: String(entry.control.value ?? ""),
      control: entry.control,
      entry,
      errorMessage: "",
      finalTranscript: "",
      lastAppliedValue: String(entry.control.value ?? ""),
      revision,
      selectionEnd: entry.control.selectionEnd,
      selectionStart: entry.control.selectionStart,
      session: null,
      writing: false,
    };
    const session = adapter.createSession({
      language: language(),
      onEnd() {
        if (active?.revision !== revision) return;
        const message = current.errorMessage ||
          (current.finalTranscript
            ? "Đã dừng nghe. Bạn hãy đọc lại nội dung vừa nhập."
            : "Đã dừng nghe; chưa có nội dung mới.");
        cleanupActive(
          revision,
          message,
          current.errorMessage ? "error" : "info",
        );
      },
      onError(code) {
        if (active?.revision !== revision || code === "aborted") return;
        current.errorMessage = speechInputErrorMessage(code);
        const session = active.session;
        active = null;
        session.abort();
        syncControls();
        setStatus(current.errorMessage, "error");
      },
      onResult(results) {
        commitFinalTranscript(current, results);
      },
      onStart() {
        if (active?.revision !== revision) return;
        setStatus(
          "Đang nghe trên thiết bị… Bấm Dừng khi nói xong.",
          "listening",
        );
      },
    });
    if (session === null) {
      setStatus(
        "Không thể khởi tạo nhận dạng giọng nói trên thiết bị.",
        "error",
      );
      return false;
    }
    current.session = session;
    active = current;
    if (!session.start()) {
      active = null;
      setStatus(
        "Không thể bắt đầu microphone. Hãy kiểm tra quyền của trình duyệt.",
        "error",
      );
      syncControls();
      return false;
    }
    syncControls();
    setStatus(
      "Đang chờ microphone trên thiết bị…",
      "listening",
    );
    return true;
  }

  function decorate(control) {
    if (
      control?.dataset?.speechEnhanced === "true" ||
      !control?.id ||
      !isSpeechInputDecoratable(control)
    ) {
      return false;
    }
    const parent = control.parentNode;
    if (!parent || typeof parent.insertBefore !== "function") return false;
    const shell = documentRef.createElement("span");
    shell.className = "speech-input-shell";
    const button = documentRef.createElement("button");
    button.type = "button";
    button.className = "speech-input-button";
    button.setAttribute("aria-controls", control.id);
    button.setAttribute("aria-pressed", "false");
    button.title = "Nhập bằng giọng nói — chỉ xử lý trên thiết bị";
    const entry = {
      button,
      control,
      inputHandler: null,
      label: inputLabel(control),
      shell,
    };
    entry.clickHandler = () => startFor(entry);
    entry.inputHandler = () => {
      if (
        active?.control === control &&
        active.writing !== true &&
        control.value !== active.lastAppliedValue
      ) {
        abortActive(
          "Đã dừng microphone vì nội dung được sửa bằng tay.",
        );
      }
    };
    button.addEventListener("click", entry.clickHandler);
    control.addEventListener("input", entry.inputHandler);
    parent.insertBefore(shell, control);
    shell.append(control, button);
    control.dataset.speechEnhanced = "true";
    decoratedControls.add(entry);
    syncDecoratedControl(entry);
    return true;
  }

  function enhance(root = documentRef) {
    let added = 0;
    for (const control of controlsInside(root)) {
      if (decorate(control)) added += 1;
    }
    return added;
  }

  function renderAvailability() {
    const messages = {
      available:
        "Sẵn sàng trên thiết bị. Âm thanh không được chuyển sang dịch vụ speech cloud.",
      checking: "Đang kiểm tra nhận dạng giọng nói trên thiết bị…",
      downloadable:
        "Cần tải gói ngôn ngữ của trình duyệt trước khi dùng microphone.",
      downloading: "Gói ngôn ngữ đang được trình duyệt tải xuống…",
      unavailable:
        "Chưa có gói nhận dạng local cho ngôn ngữ này. Microphone đã bị khóa an toàn.",
      unsupported:
        "Trình duyệt này chưa hỗ trợ nhận dạng giọng nói on-device có thể kiểm chứng.",
    };
    const kind = availability === "available"
      ? "success"
      : availability === "checking" || availability === "downloading"
        ? "info"
        : "warning";
    setStatus(messages[availability] ?? messages.unavailable, kind);
    const install = installButton();
    const languageSelect = languageControl();
    if (install) {
      setBooleanProperty(
        install,
        "hidden",
        availability !== "downloadable",
      );
    }
    if (languageSelect) {
      setBooleanProperty(
        languageSelect,
        "disabled",
        availability === "downloading",
      );
    }
    syncControls();
  }

  async function refreshAvailability() {
    const revision = ++availabilityRevision;
    availability = adapter.supported ? "checking" : "unsupported";
    renderAvailability();
    if (!adapter.supported) return availability;
    let next = "unavailable";
    try {
      next = await adapter.availability(language());
    } catch (_) {
      next = "unavailable";
    }
    if (revision !== availabilityRevision) return availability;
    availability = next;
    renderAvailability();
    return availability;
  }

  async function installLanguage() {
    if (availability !== "downloadable") return false;
    abortActive("");
    availability = "downloading";
    renderAvailability();
    let installed = false;
    try {
      installed = await adapter.install(language());
    } catch (_) {
      installed = false;
    }
    if (!installed) {
      availability = "unavailable";
      renderAvailability();
      return false;
    }
    await refreshAvailability();
    return availability === "available";
  }

  function handleMutations(records) {
    for (const record of records) {
      for (const node of Array.from(record.addedNodes ?? [])) enhance(node);
    }
    if (
      active !== null &&
      (!controlIsConnected(active.control, documentRef) ||
        !isSpeechInputEligible(active.control))
    ) {
      abortActive("Đã dừng microphone vì ô nhập liệu không còn khả dụng.");
    }
    syncControls();
  }

  function handleVisibilityChange() {
    if (documentRef.hidden) {
      abortActive("Đã dừng microphone khi dashboard không còn hiển thị.");
    }
  }

  function handleLanguageChange() {
    abortActive("");
    const control = languageControl();
    if (!control) return;
    control.value = language();
    void refreshAvailability();
  }

  function handleInstallClick() {
    void installLanguage();
  }

  function handlePageHide() {
    abortActive("");
  }

  function handlePanelChange() {
    abortActive("Đã dừng microphone khi bạn chuyển mục trên dashboard.");
  }

  function initialize() {
    if (initialized) return false;
    if (
      !status() ||
      !languageControl() ||
      !installButton() ||
      !stopButton() ||
      !documentRef.body
    ) {
      return false;
    }
    initialized = true;
    languageControl().value = language();
    enhance(documentRef);
    languageControl().addEventListener("change", handleLanguageChange);
    installButton().addEventListener("click", handleInstallClick);
    stopButton().addEventListener("click", stopActive);
    documentRef.addEventListener("visibilitychange", handleVisibilityChange);
    windowRef.addEventListener(
      DASHBOARD_PANEL_CHANGE_EVENT,
      handlePanelChange,
    );
    windowRef.addEventListener("pagehide", handlePageHide);
    if (typeof MutationObserverClass === "function") {
      observer = new MutationObserverClass(handleMutations);
      observer.observe(documentRef.body, {
        attributeFilter: ["data-speech-input", "disabled", "hidden", "readonly"],
        attributes: true,
        childList: true,
        subtree: true,
      });
    }
    void refreshAvailability();
    return true;
  }

  function destroy() {
    if (!initialized) return;
    abortActive("");
    availabilityRevision += 1;
    observer?.disconnect();
    observer = null;
    languageControl()?.removeEventListener("change", handleLanguageChange);
    installButton()?.removeEventListener("click", handleInstallClick);
    stopButton()?.removeEventListener("click", stopActive);
    documentRef.removeEventListener(
      "visibilitychange",
      handleVisibilityChange,
    );
    windowRef.removeEventListener(
      DASHBOARD_PANEL_CHANGE_EVENT,
      handlePanelChange,
    );
    windowRef.removeEventListener("pagehide", handlePageHide);
    for (const entry of decoratedControls) {
      entry.button.removeEventListener("click", entry.clickHandler);
      entry.control.removeEventListener("input", entry.inputHandler);
      delete entry.control.dataset.speechEnhanced;
      const parent = entry.shell.parentNode;
      if (parent) {
        parent.insertBefore(entry.control, entry.shell);
        entry.shell.remove();
      }
    }
    decoratedControls.clear();
    initialized = false;
  }

  return Object.freeze({
    abort: abortActive,
    destroy,
    enhance,
    initialize,
    installLanguage,
    refreshAvailability,
    stop: stopActive,
  });
}

let defaultController = null;

export function initializeSpeechInput(options = {}) {
  defaultController = createSpeechInputController(options);
  return defaultController.initialize() ? defaultController : null;
}
