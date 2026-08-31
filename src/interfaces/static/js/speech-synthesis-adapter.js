function validLanguageTag(value) {
  const language = typeof value === "string" ? value.trim() : "";
  if (
    !language ||
    language.length > 64 ||
    !/^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$/u.test(language)
  ) {
    return "";
  }
  return language.toLowerCase();
}

function languageBase(language) {
  return language.split("-", 1)[0];
}

function frozenResult(started, reason = "") {
  return Object.freeze(
    started ? { started: true } : { started: false, reason },
  );
}

function safelyInvoke(callback, value) {
  if (typeof callback !== "function") return;
  try {
    callback(value);
  } catch (_) {
    // Consumer callbacks must not break browser speech lifecycle cleanup.
  }
}

export function createLocalSpeechSynthesisAdapter(scope = globalThis) {
  const synthesis = scope?.speechSynthesis;
  const Utterance = scope?.SpeechSynthesisUtterance;
  const supported = Boolean(
    synthesis &&
      typeof Utterance === "function" &&
      typeof synthesis.getVoices === "function" &&
      typeof synthesis.speak === "function" &&
      typeof synthesis.cancel === "function",
  );

  function listLocalVoices(language) {
    if (!supported) return Object.freeze([]);
    const normalizedLanguage = validLanguageTag(language);
    if (!normalizedLanguage) return Object.freeze([]);

    let voices;
    try {
      voices = Array.from(synthesis.getVoices() ?? []);
    } catch (_) {
      return Object.freeze([]);
    }

    const base = languageBase(normalizedLanguage);
    const exact = [];
    const sameBase = [];
    for (const voice of voices) {
      if (!voice || voice.localService !== true) continue;
      const voiceLanguage = validLanguageTag(voice.lang);
      if (!voiceLanguage) continue;
      if (voiceLanguage === normalizedLanguage) {
        exact.push(voice);
      } else if (languageBase(voiceLanguage) === base) {
        sameBase.push(voice);
      }
    }
    return Object.freeze([...exact, ...sameBase]);
  }

  function hasLocalVoice(language) {
    return listLocalVoices(language).length > 0;
  }

  function speak({
    text,
    language,
    rate = 1,
    voiceName = "",
    onStart,
    onEnd,
    onError,
  } = {}) {
    if (!supported) return frozenResult(false, "unsupported");
    if (typeof text !== "string" || !text.trim()) {
      return frozenResult(false, "empty_text");
    }
    const normalizedLanguage = validLanguageTag(language);
    if (!normalizedLanguage) {
      return frozenResult(false, "invalid_language");
    }
    const normalizedRate = Number(rate);
    if (
      !Number.isFinite(normalizedRate) ||
      normalizedRate < 0.1 ||
      normalizedRate > 10
    ) {
      return frozenResult(false, "invalid_rate");
    }

    const voices = listLocalVoices(normalizedLanguage);
    if (voices.length === 0) {
      return frozenResult(false, "local_voice_unavailable");
    }
    const requestedName = typeof voiceName === "string" ? voiceName.trim() : "";
    const voice =
      (requestedName
        ? voices.find((candidate) => candidate.name === requestedName)
        : null) ?? voices[0];

    let utterance;
    try {
      utterance = new Utterance(text);
      utterance.lang = voice.lang;
      utterance.rate = normalizedRate;
      utterance.voice = voice;
    } catch (_) {
      return frozenResult(false, "utterance_unavailable");
    }

    function cleanup() {
      utterance.onstart = null;
      utterance.onend = null;
      utterance.onerror = null;
    }
    utterance.onstart = () => safelyInvoke(onStart);
    utterance.onend = () => {
      cleanup();
      safelyInvoke(onEnd);
    };
    utterance.onerror = (event) => {
      cleanup();
      safelyInvoke(onError, String(event?.error || "synthesis_failed"));
    };

    try {
      synthesis.speak(utterance);
    } catch (_) {
      cleanup();
      return frozenResult(false, "start_failed");
    }
    return frozenResult(true);
  }

  function cancel() {
    if (!supported) return false;
    try {
      synthesis.cancel();
      return true;
    } catch (_) {
      return false;
    }
  }

  function subscribeVoicesChanged(listener) {
    if (!supported || typeof listener !== "function") return () => {};
    const wrapped = () => safelyInvoke(listener);
    if (
      typeof synthesis.addEventListener === "function" &&
      typeof synthesis.removeEventListener === "function"
    ) {
      synthesis.addEventListener("voiceschanged", wrapped);
      return () => {
        try {
          synthesis.removeEventListener("voiceschanged", wrapped);
        } catch (_) {
          // The browser may already have released the synthesis object.
        }
      };
    }

    let previous;
    try {
      previous = synthesis.onvoiceschanged;
      synthesis.onvoiceschanged = wrapped;
    } catch (_) {
      return () => {};
    }
    return () => {
      try {
        if (synthesis.onvoiceschanged === wrapped) {
          synthesis.onvoiceschanged = previous ?? null;
        }
      } catch (_) {
        // The browser may already have released the synthesis object.
      }
    };
  }

  return Object.freeze({
    supported,
    listLocalVoices,
    hasLocalVoice,
    speak,
    cancel,
    subscribeVoicesChanged,
  });
}
