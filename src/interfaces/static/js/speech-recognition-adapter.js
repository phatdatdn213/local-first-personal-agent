const AVAILABILITY_VALUES = new Set([
  "available",
  "downloadable",
  "downloading",
  "unavailable",
]);

function localRecognitionConstructor(scope) {
  return typeof scope?.SpeechRecognition === "function"
    ? scope.SpeechRecognition
    : null;
}

function supportsRequiredLocalContract(Recognition) {
  if (
    Recognition === null ||
    typeof Recognition.available !== "function" ||
    typeof Recognition.install !== "function"
  ) {
    return false;
  }
  try {
    const probe = new Recognition();
    if (!("processLocally" in probe)) return false;
    probe.processLocally = true;
    return probe.processLocally === true;
  } catch (_) {
    return false;
  }
}

function availabilityValue(value) {
  return AVAILABILITY_VALUES.has(value) ? value : "unavailable";
}

export function createOnDeviceSpeechRecognitionAdapter(
  scope = globalThis,
) {
  const Recognition = localRecognitionConstructor(scope);
  const secureContext = scope?.isSecureContext === true;
  const supported =
    secureContext && supportsRequiredLocalContract(Recognition);

  return Object.freeze({
    supported,

    async availability(language) {
      if (!supported) return "unsupported";
      try {
        return availabilityValue(
          await Recognition.available({
            langs: [language],
            processLocally: true,
          }),
        );
      } catch (_) {
        return "unavailable";
      }
    },

    async install(language) {
      if (!supported) return false;
      try {
        return (
          await Recognition.install({
            langs: [language],
            processLocally: true,
          })
        ) === true;
      } catch (_) {
        return false;
      }
    },

    createSession({ language, onEnd, onError, onResult, onStart }) {
      if (!supported) return null;
      let recognition;
      try {
        recognition = new Recognition();
        if (!("processLocally" in recognition)) return null;
        recognition.processLocally = true;
        if (recognition.processLocally !== true) return null;
        recognition.lang = language;
        recognition.continuous = false;
        recognition.interimResults = true;
        recognition.maxAlternatives = 1;
        recognition.onstart = () => onStart?.();
        recognition.onresult = (event) => onResult?.(event?.results);
        recognition.onerror = (event) =>
          onError?.(String(event?.error || ""));
        recognition.onend = () => onEnd?.();
      } catch (_) {
        return null;
      }

      return Object.freeze({
        abort() {
          try {
            recognition.abort();
          } catch (_) {
            // The browser may already have ended the recognition session.
          }
        },
        start() {
          try {
            recognition.start();
            return true;
          } catch (_) {
            return false;
          }
        },
        stop() {
          try {
            recognition.stop();
          } catch (_) {
            // The browser may already be stopping the recognition session.
          }
        },
      });
    },
  });
}
