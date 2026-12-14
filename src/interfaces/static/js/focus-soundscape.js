import { element } from "./ui.js";

const STORAGE_KEY = "tro-li-focus-soundscape-settings-v1";
const LAYERS = {
  environment: { prefix: "focusEnvironment", source: "window_rain", label: "âm thanh môi trường" },
  music: { prefix: "focusMusic", source: "ambient_music", label: "nhạc nền" },
};
const ENVIRONMENT = {
  window_rain: 220, distant_waves: 150, gentle_stream: 560, leaf_wind: 0,
  brown_noise: 28, fire: 0, night_garden: 0, wind_chimes: 0,
};
const LEGACY_ENVIRONMENT = { rain: "window_rain", white_noise: "brown_noise", insects: "night_garden" };
const PRESETS = {
  reading: ["window_rain", 28, "sparse_piano", 38],
  deep_work: ["brown_noise", 30, "ambient_music", 28],
  routine: ["leaf_wind", 27, "soft_lofi", 38],
  planning: ["gentle_stream", 28, "acoustic_guitar", 36],
  break: ["distant_waves", 35, "gentle_melody", 25],
};
const TRACKS = {
  ambient_music: [
    [48, 55, 64], [45, 52, 60], [41, 48, 57], [43, 50, 59],
    [52, 55, 62], [45, 52, 64], [41, 53, 60], [43, 55, 62],
    [48, 55, 67], [40, 52, 59], [41, 57, 64], [43, 50, 60],
  ],
  gentle_melody: [
    [60, 64, 67, 72], [57, 60, 64, 69], [53, 57, 60, 65], [55, 59, 62, 67],
    [64, 67, 71, 76], [62, 65, 69, 74], [60, 65, 69, 72], [59, 62, 67, 71],
    [60, 64, 67, 76], [57, 64, 69, 72], [53, 60, 65, 69], [55, 62, 67, 71],
  ],
  soft_keys: [
    [50, 57, 65, 69], [46, 53, 62, 65], [53, 60, 64, 69], [48, 55, 62, 67],
    [55, 62, 65, 70], [46, 57, 62, 65], [52, 55, 60, 64], [57, 64, 67, 72],
    [50, 62, 65, 72], [46, 53, 60, 65], [53, 57, 64, 69], [57, 62, 64],
  ],
  sparse_piano: [
    [48, 67, 72], [45, 64, 69], [41, 60, 65], [43, 62, 67],
    [52, 67, 71], [45, 72], [41, 69, 72], [43, 67],
    [48, 76, 72], [45, 69, 64], [41, 65, 60], [43, 62],
  ],
  acoustic_guitar: [
    [50, 57, 62, 66], [47, 54, 59, 62], [43, 50, 59, 62], [45, 52, 57, 64],
    [54, 57, 62, 69], [47, 59, 62, 66], [52, 55, 59, 67], [45, 52, 59, 64],
    [50, 57, 66, 69], [43, 50, 62, 67], [47, 54, 62, 66], [45, 57, 62, 64],
  ],
  soft_lofi: [
    [45, 55, 60, 64], [50, 57, 60, 65], [43, 53, 59, 62], [48, 55, 59, 64],
    [41, 52, 57, 60], [46, 53, 57, 62], [40, 50, 55, 59], [43, 50, 55, 60],
    [45, 55, 60, 67], [50, 53, 60, 64], [43, 53, 59, 65], [48, 52, 59, 62],
  ],
  light_harp: [
    [53, 60, 65, 69, 72], [50, 57, 62, 65, 69], [46, 53, 58, 62, 65], [48, 55, 60, 64, 67],
    [57, 60, 65, 72, 77], [50, 60, 65, 69, 74], [55, 62, 67, 70, 74], [48, 55, 65, 67, 72],
    [53, 60, 69, 72, 77], [50, 57, 65, 69, 72], [46, 58, 62, 65, 70], [48, 55, 60, 67, 72],
  ],
  warm_synth: [
    [40, 52, 55, 59], [36, 48, 55, 59], [43, 50, 55, 62], [38, 50, 54, 57],
    [45, 52, 57, 60], [36, 52, 55, 60], [43, 55, 59, 62], [47, 54, 57, 62],
    [40, 52, 55, 62], [36, 48, 55, 64], [45, 52, 57, 64], [47, 54, 59, 62],
  ],
  gentle_flute: [
    [67, 69, 71], [74, 71], [69, 67, 64], [66, 69],
    [71, 74, 76], [74, 72], [71, 67, 69], [66, 64],
    [67, 71, 74], [76, 74], [72, 69, 66], [69, 67],
  ],
};

function acceptsSource(layer, source) {
  if (typeof source !== "string") return false;
  if (layer === "environment") return Object.hasOwn(ENVIRONMENT, source);
  return layer === "music" && Object.hasOwn(TRACKS, source);
}

function volume(value, fallback = 0.35) {
  return Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : fallback;
}

export function normalizeFocusSoundscapeSettings(value) {
  const settings = { version: 2 };
  for (const [layer, defaults] of Object.entries(LAYERS)) {
    const saved = value?.version === 2 ? value[layer] : null;
    let source = saved?.source;
    if (layer === "environment" && typeof source === "string" &&
        Object.hasOwn(LEGACY_ENVIRONMENT, source)) source = LEGACY_ENVIRONMENT[source];
    settings[layer] = {
      source: acceptsSource(layer, source) ? source : defaults.source,
      volume: volume(saved?.volume),
    };
  }
  if (value?.version === 1) {
    if (value.kind === "white_noise" || value.kind === "ambient_rain") {
      settings.environment.source = value.kind === "ambient_rain" ? "window_rain" : "brown_noise";
      settings.environment.volume = volume(value.volume);
    }
    if (value.kind === "ambient_music" || value.kind === "ambient_rain") {
      settings.music.volume = volume(value.volume);
    }
  }
  return settings;
}

export function loadFocusSoundscapeSettings(storage) {
  try {
    return normalizeFocusSoundscapeSettings(JSON.parse((storage ?? localStorage).getItem(STORAGE_KEY)));
  } catch {
    return normalizeFocusSoundscapeSettings();
  }
}

export function saveFocusSoundscapeSettings(settings, storage) {
  try {
    const target = storage ?? localStorage;
    let previous;
    try {
      previous = JSON.parse(target.getItem(STORAGE_KEY));
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error;
    }
    if (Number.isSafeInteger(previous?.version) && previous.version > 2) return false;
    target.setItem(STORAGE_KEY, JSON.stringify(normalizeFocusSoundscapeSettings(settings)));
    return true;
  } catch {
    return false;
  }
}

function fillEnvironment(samples, rate, source) {
  const seconds = samples.length / rate;
  if (source === "night_garden") return addGardenChirps(samples, rate, seconds);
  if (source === "leaf_wind") return addLeafRustle(samples, rate, seconds);
  if (source === "fire") return addFireCrackles(samples, rate, seconds);
  if (source === "wind_chimes") return addWindChimes(samples, rate, seconds);

  const smoothing = 1 - Math.exp(-2 * Math.PI * ENVIRONMENT[source] / rate);
  const dropDecay = Math.exp(-1 / (0.017 * rate));
  let softened = 0;
  let ripple = 0;
  let dropPhase = 0;
  let dropStep = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const noise = Math.random() * 2 - 1;
    softened += smoothing * (noise - softened);
    switch (source) {
      case "window_rain":
        samples[i] = 0.32 * softened;
        break;
      case "gentle_stream": {
        ripple *= dropDecay;
        if (Math.random() < 39 / rate) {
          ripple = Math.random() * 0.14;
          dropPhase = 0;
          dropStep = 2 * Math.PI * (300 + Math.random() * 950) / rate;
        }
        dropPhase += dropStep;
        samples[i] = 0.63 * softened + ripple * Math.sin(dropPhase);
        break;
      }
      case "distant_waves":
        samples[i] = softened * (0.35 + 0.9 * (0.5 - 0.5 * Math.cos(4 * Math.PI * i / samples.length)) ** 2);
        break;
      case "brown_noise":
        samples[i] = 2.3 * softened;
        break;
    }
  }
  if (source === "window_rain") addWindowDrops(samples, rate, seconds);
  const edge = Math.round(rate * 0.018);
  for (let i = 0; i < edge; i += 1) {
    const fade = i / edge;
    samples[i] *= fade;
    samples[samples.length - 1 - i] *= fade;
  }
}

function addFireCrackles(samples, rate, seconds) {
  for (let time = 0.16; time < seconds - 0.04;) {
    const level = 0.10 + 0.38 * Math.random() ** 2;
    const frames = Math.round(rate * (0.006 + Math.random() * 0.022));
    const offset = Math.round(time * rate);
    let softened = 0;
    for (let i = 0; i < frames; i += 1) {
      const noise = Math.random() * 2 - 1;
      softened += 0.26 * (noise - softened);
      const progress = i / frames;
      const envelope = Math.min(1, progress * 24) * (1 - progress) ** 3;
      samples[offset + i] = level * (0.45 * noise + 0.55 * softened) * envelope;
    }
    time += 0.035 - 0.13 * Math.log(1 - Math.random());
  }
}

function addWindChimes(samples, rate, seconds) {
  const tubes = [523.25, 659.25, 783.99, 880, 1046.5];
  for (let time = 0.35; time < seconds - 3.4;) {
    const strikes = 2 + Math.floor(Math.random() * 3);
    for (let strike = 0; strike < strikes; strike += 1) {
      const offset = Math.round(time * rate);
      const step = 2 * Math.PI * tubes[Math.floor(Math.random() * tubes.length)] / rate;
      const level = (0.09 + 0.13 * Math.random()) / (1 + 0.16 * strike);
      const frames = Math.min(Math.round(rate * 1.65), samples.length - offset);
      for (let i = 0; i < frames; i += 1) {
        const t = i / rate;
        const phase = step * i;
        const ring = Math.sin(phase) * Math.exp(-3.8 * t);
        const glint = 0.38 * Math.sin(2.76 * phase) * Math.exp(-11 * t)
          + 0.14 * Math.sin(3.62 * phase) * Math.exp(-21 * t);
        const envelope = Math.min(1, 360 * t, 12 * (1 - i / frames));
        samples[offset + i] += level * envelope * (ring + glint);
      }
      time += 0.13 + 0.28 * Math.random();
    }
    time += 2.2 + 2.0 * Math.random();
  }
}

function addWindowDrops(samples, rate, seconds) {
  for (let time = 0.045; time < seconds;) {
    const offset = Math.round(time * rate);
    const pitch = 1150 + Math.random() * 1450;
    const weight = 0.07 + 0.30 * Math.random() ** 2;
    const frames = Math.min(Math.round(rate * 0.017), samples.length - offset);
    for (let i = 0; i < frames; i += 1) {
      const t = i / rate;
      const tap = 0.52 * Math.sin(2 * Math.PI * pitch * t)
        + 0.22 * Math.sin(2 * Math.PI * pitch * 1.43 * t);
      const splash = (Math.random() * 2 - 1) * Math.exp(-650 * t);
      samples[offset + i] += weight * (tap + splash) * Math.min(1, 1900 * t) * Math.exp(-300 * t);
    }
    time += 0.012 - Math.log(1 - Math.random()) * 0.046;
  }
}

function addLeafRustle(samples, rate, seconds) {
  const fastFilter = 1 - Math.exp(-2 * Math.PI * 2600 / rate);
  const slowFilter = 1 - Math.exp(-2 * Math.PI * 580 / rate);
  for (let time = 0.4; time < seconds - 0.1;) {
    const duration = 0.7 + Math.random() * 2.5;
    const weight = 0.18 + Math.random() * 0.45;
    const offset = Math.round(time * rate);
    const frames = Math.min(Math.round(rate * duration), samples.length - offset);
    let fast = 0;
    let slow = 0;
    let flutter = 0;
    for (let i = 0; i < frames; i += 1) {
      const noise = Math.random() * 2 - 1;
      const gust = Math.sin(Math.PI * i / frames) ** 2;
      fast += fastFilter * (noise - fast);
      slow += slowFilter * (fast - slow);
      flutter *= 1 - 42 / rate;
      if (Math.random() < (7 + 35 * gust) / rate) flutter = 0.25 + 0.75 * Math.random();
      samples[offset + i] += weight * gust * (0.25 + 0.75 * flutter) * (fast - slow);
    }
    time += duration + 0.16 + Math.random() * 1.25;
  }
}

function addGardenChirps(samples, rate, seconds) {
  const voices = [
    { pitch: 3280, level: 0.19, offset: 0.42, gap: 1.05, period: 0.044 },
    { pitch: 3630, level: 0.07, offset: 1.7, gap: 1.85, period: 0.060 },
  ];
  for (const voice of voices) {
    for (let time = voice.offset; time < seconds - 0.4;) {
      const pitch = voice.pitch + Math.random() * 65;
      const count = 3 + Math.floor(Math.random() * 3);
      const strength = voice.level * (0.6 + 0.4 * Math.random());
      for (let pulse = 0; pulse < count; pulse += 1) {
        const offset = Math.round(time * rate);
        const frames = Math.round(rate * (0.016 + Math.random() * 0.014));
        const emphasis = 0.56 + 0.44 * Math.sin(Math.PI * (pulse + 1) / (count + 1));
        for (let i = 0; i < frames && offset + i < samples.length; i += 1) {
          const progress = i / frames;
          const phase = 2 * Math.PI * (pitch - 28 * progress) * i / rate;
          const envelope = Math.min(1, progress * 6) * (1 - progress) ** 2;
          const texture = 0.80 + 0.20 * (Math.random() * 2 - 1);
          samples[offset + i] += strength * emphasis * texture * envelope * Math.sin(phase);
        }
        time += voice.period * (0.84 + 0.32 * Math.random());
      }
      time += voice.gap * (0.55 + Math.random());
    }
  }
}

function fillMusic(samples, rate, source, barSeconds) {
  if (source === "gentle_flute") return fillFlute(samples, rate, barSeconds);
  const synth = source === "warm_synth";
  const pad = source === "ambient_music" || synth;
  const keys = source === "soft_keys";
  const piano = source === "sparse_piano";
  const guitar = source === "acoustic_guitar";
  const lofi = source === "soft_lofi";
  const harp = source === "light_harp";
  const spacing = pad ? 0.07 : piano ? 1.16 : guitar ? 0.37 : lofi ? 0.055 : keys ? 0.65 : 0.48;
  const overlap = pad ? 0.65 : 0.26;
  const attack = pad ? 0.62 : guitar || harp ? 0.022 : 0.045;
  const release = pad ? 0.85 : 0.36;
  const decay = guitar || harp ? 2.85 : 1.9;
  const level = pad ? 0.105 : lofi ? 0.14 : 0.16;
  for (const [bar, chord] of TRACKS[source].entries()) {
    for (const [index, note] of chord.entries()) {
      const start = index * spacing;
      const duration = piano ? Math.min(2.6, barSeconds - start) : barSeconds - start + overlap;
      const offset = Math.round((bar * barSeconds + start) * rate);
      const frames = Math.min(Math.floor(duration * rate),
        piano ? samples.length - offset : samples.length);
      const phaseStep = 2 * Math.PI * 440 * 2 ** ((note - 69) / 12) / rate;
      for (let i = 0; i < frames; i += 1) {
        const progress = i / frames;
        const time = i / rate;
        const fade = Math.min(1, time / attack, (duration - time) / release);
        const envelope = piano
          ? Math.min(1, progress * 36, (1 - progress) * 8) * Math.exp(-3 * progress)
          : fade * (pad ? 0.84 + 0.16 * Math.sin(Math.PI * progress) ** 2 : Math.exp(-decay * progress));
        const phase = phaseStep * i;
        const overtone = guitar
          ? Math.exp(-5 * progress) * (0.44 * Math.sin(2 * phase) + 0.22 * Math.sin(3 * phase))
          : harp ? 0.28 * Math.exp(-8 * progress) * Math.sin(3 * phase)
          : keys || piano || lofi || synth ? 0.20 * Math.sin(2 * phase) : 0;
        // Carry the soft tail across the last-to-first bar transition as well.
        const frame = offset + i;
        samples[frame < samples.length ? frame : frame - samples.length] +=
          level * envelope * (Math.sin(phase) + overtone);
      }
    }
  }
  if (lofi) addLofiBeat(samples, rate);
}

function fillFlute(samples, rate, barSeconds) {
  for (const [bar, phrase] of TRACKS.gentle_flute.entries()) {
    for (const [index, note] of phrase.entries()) {
      const offset = Math.round((bar * barSeconds + 0.18 + index * 1.03) * rate);
      const seconds = index === phrase.length - 1 ? 1.3 : 0.82;
      const frames = Math.round(seconds * rate);
      const step = 2 * Math.PI * 440 * 2 ** ((note - 69) / 12) / rate;
      let phase = 0;
      for (let i = 0; i < frames; i += 1) {
        const time = i / rate;
        const envelope = Math.min(1, time / 0.14, (seconds - time) / 0.24) ** 2;
        const vibrato = 0.004 * Math.min(1, time / 0.4) * Math.sin(2 * Math.PI * 4.8 * time);
        phase += step * (1 + vibrato);
        const breath = (Math.random() * 2 - 1) * (0.015 + 0.035 * (1 - envelope));
        const tone = Math.sin(phase) + 0.12 * Math.sin(2 * phase) + 0.045 * Math.sin(3 * phase);
        samples[offset + i] = 0.20 * envelope * (tone + breath);
      }
    }
  }
}

function addLofiBeat(samples, rate) {
  const beatFrames = Math.round(rate * 0.8);
  for (let offset = 0, beat = 0; offset < samples.length; offset += beatFrames, beat += 1) {
    const kick = beat % 2 === 0;
    const frames = Math.min(Math.round(rate * 0.15), samples.length - offset);
    for (let i = 0; i < frames; i += 1) {
      const time = i / rate;
      const envelope = Math.min(1, 220 * time) * Math.exp(-(kick ? 32 : 56) * time);
      const hit = kick ? Math.sin(2 * Math.PI * (78 - 110 * time) * time)
        : 0.7 * Math.sin(2 * Math.PI * 170 * time) + 0.3 * (Math.random() * 2 - 1);
      samples[offset + i] += (kick ? 0.17 : 0.075) * envelope * hit;
    }
  }
}

function buildBuffer(context, layer, source) {
  const rate = context.sampleRate;
  const barSeconds = source === "gentle_melody" ? 3 : source === "soft_lofi" ? 3.2 : 4;
  const seconds = layer === "music" ? barSeconds * TRACKS[source].length
    : source === "night_garden" || source === "wind_chimes" ? 24 : 18;
  const buffer = context.createBuffer(1, Math.round(rate * seconds), rate);
  const samples = buffer.getChannelData(0);
  if (layer === "music") fillMusic(samples, rate, source, barSeconds);
  else fillEnvironment(samples, rate, source);
  return buffer;
}

export function createFocusSoundscapeAudio(scope = globalThis) {
  const AudioContextClass = scope.AudioContext ?? scope.webkitAudioContext;
  const supported = typeof AudioContextClass === "function";
  const channels = new Map();
  let context;

  function stop(layer) {
    const channel = channels.get(layer);
    if (!channel) return;
    channels.delete(layer);
    channel.gain?.disconnect();
    channel.node?.disconnect();
    if (channel.started) channel.node.stop();
  }

  function applyVolume(channel) {
    channel.gain?.gain.setTargetAtTime(channel.volume * 0.22, context.currentTime, 0.04);
  }

  async function start(layer, source, initialVolume) {
    if (!supported || !acceptsSource(layer, source)) return false;
    stop(layer);
    const channel = { volume: volume(initialVolume, 0), started: false };
    channels.set(layer, channel);
    try {
      if (!context || context.state === "closed") context = new AudioContextClass();
      if (context.state !== "running") await context.resume();
      if (channels.get(layer) !== channel) return false;
      if (context.state !== "running") {
        stop(layer);
        return false;
      }
      channel.node = context.createBufferSource();
      channel.node.buffer = buildBuffer(context, layer, source);
      channel.node.loop = true;
      channel.gain = context.createGain();
      channel.gain.gain.value = 0;
      channel.node.connect(channel.gain);
      channel.gain.connect(context.destination);
      applyVolume(channel);
      channel.node.start();
      channel.started = true;
      return true;
    } catch {
      if (channels.get(layer) === channel) stop(layer);
      return false;
    }
  }

  return {
    supported,
    start,
    stop,
    setVolume(layer, value) {
      const channel = channels.get(layer);
      if (channel) {
        channel.volume = volume(value, 0);
        applyVolume(channel);
      }
    },
    async destroy() {
      for (const layer of channels.keys()) stop(layer);
      const closing = context;
      context = null;
      if (closing && closing.state !== "closed") await closing.close().catch(() => {});
    },
  };
}

export function createFocusSoundscapeController({
  getElement = element,
  loadSettings = loadFocusSoundscapeSettings,
  saveSettings = saveFocusSoundscapeSettings,
  audio = createFocusSoundscapeAudio(),
  windowRef = globalThis.window,
} = {}) {
  const cleanups = [];
  const requests = new Map();

  function listen(target, type, callback) {
    target.addEventListener(type, callback);
    cleanups.push(() => target.removeEventListener(type, callback));
  }

  function initialize() {
    if (cleanups.length) return false;
    const presetSelect = getElement("focusSoundPreset");
    const presetPlay = getElement("focusSoundPresetPlay");
    if (!presetSelect || !presetPlay) return false;
    const controls = Object.entries(LAYERS).map(([layer, { prefix, label }]) => ({
      layer, label,
      select: getElement(prefix + "Source"),
      slider: getElement(prefix + "Volume"),
      amount: getElement(prefix + "VolumeValue"),
      button: getElement(prefix + "Toggle"),
      status: getElement(prefix + "Status"),
    }));
    if (controls.some(({ select, slider, amount, button, status }) =>
      !select || !slider || !amount || !button || !status)) return false;
    const settings = normalizeFocusSoundscapeSettings(loadSettings());
    const stopAll = [];
    const applyLayer = {};
    for (const { layer, label, select, slider, amount, button, status } of controls) {
      const preference = settings[layer];
      function renderPreference() {
        select.value = preference.source;
        slider.value = String(Math.round(preference.volume * 100));
        amount.value = slider.value + "%";
      }
      renderPreference();
      select.disabled = slider.disabled = button.disabled = !audio.supported;
      button.textContent = "Phát " + label;
      status.textContent = audio.supported ? "Đã dừng." : "Trình duyệt không hỗ trợ phát âm thanh.";

      function stop() {
        requests.delete(layer);
        audio.stop(layer);
        button.textContent = "Phát " + label;
        status.textContent = "Đã dừng.";
      }

      async function play() {
        const request = {};
        requests.set(layer, request);
        button.textContent = "Dừng " + label;
        status.textContent = "Đang chuẩn bị âm thanh…";
        const played = await audio.start(layer, preference.source, preference.volume);
        if (requests.get(layer) !== request) return;
        if (played) {
          status.textContent = "Đang phát.";
        } else {
          stop();
          status.textContent = "Không thể phát âm thanh. Hãy thử bấm Phát lại.";
        }
      }

      function persist() {
        if (!saveSettings(settings)) status.textContent = "Lựa chọn chỉ được giữ trong tab này.";
      }

      listen(button, "click", () => {
        if (requests.has(layer)) stop();
        else void play();
      });
      listen(select, "change", () => {
        if (!acceptsSource(layer, select.value)) {
          select.value = preference.source;
          return;
        }
        preference.source = select.value;
        if (requests.has(layer)) void play();
        persist();
      });
      listen(slider, "input", () => {
        preference.volume = volume(Number(slider.value) / 100, preference.volume);
        amount.value = slider.value + "%";
        audio.setVolume(layer, preference.volume);
      });
      listen(slider, "change", persist);
      applyLayer[layer] = (source, percent) => {
        preference.source = source;
        preference.volume = percent / 100;
        renderPreference();
        return play();
      };
      stopAll.push(() => { if (requests.has(layer)) stop(); });
    }
    function syncPresetButton() {
      presetPlay.disabled = !audio.supported || !Object.hasOwn(PRESETS, presetSelect.value);
    }
    presetSelect.disabled = !audio.supported;
    presetSelect.value = "";
    syncPresetButton();
    listen(presetSelect, "change", syncPresetButton);
    listen(presetPlay, "click", () => {
      const key = presetSelect.value;
      if (!audio.supported || !Object.hasOwn(PRESETS, key)) return;
      const [environment, environmentVolume, music, musicVolume] = PRESETS[key];
      void applyLayer.environment(environment, environmentVolume);
      void applyLayer.music(music, musicVolume);
      saveSettings(settings);
    });
    if (windowRef) listen(windowRef, "pagehide", () => stopAll.forEach((stop) => stop()));
    cleanups.push(...stopAll);
    return true;
  }

  function destroy() {
    if (!cleanups.length) return false;
    for (const cleanup of cleanups.splice(0)) cleanup();
    void audio.destroy();
    return true;
  }

  return { destroy, initialize };
}

let defaultController;

export function initializeFocusSoundscape() {
  defaultController ??= createFocusSoundscapeController();
  return defaultController.initialize();
}

export function destroyFocusSoundscape() {
  const destroyed = defaultController?.destroy() ?? false;
  defaultController = undefined;
  return destroyed;
}
