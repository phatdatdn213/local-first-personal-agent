import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiUrl = dataModule("export function element() { return null; }");
const source = (
  await readFile(
    new URL("../../src/interfaces/static/js/focus-soundscape.js", import.meta.url),
    "utf8",
  )
).replace('"./ui.js"', JSON.stringify(uiUrl));
const soundscape = await import(dataModule(source));
const ENVIRONMENT_CHOICES = [
  "window_rain", "distant_waves", "gentle_stream", "leaf_wind", "brown_noise", "fire", "night_garden",
  "wind_chimes",
];
const MUSIC_CHOICES = [
  "ambient_music", "gentle_melody", "soft_keys", "sparse_piano", "acoustic_guitar", "soft_lofi",
  "light_harp", "warm_synth", "gentle_flute",
];

test("dashboard renders a separate selector, volume and toggle for each layer", async () => {
  const dashboard = await readFile(
    new URL("../../src/interfaces/static/dashboard.html", import.meta.url), "utf8",
  );
  const layers = {
    focusEnvironment: ENVIRONMENT_CHOICES,
    focusMusic: MUSIC_CHOICES,
  };
  for (const [prefix, sources] of Object.entries(layers)) {
    const select = dashboard.split(`id="${prefix}Source">`)[1].split("</select>")[0];
    assert.deepEqual([...select.matchAll(/<option value="([^"]+)"/g)].map((m) => m[1]), sources);
    for (const suffix of ["Toggle", "Volume", "VolumeValue", "Status"]) {
      assert.equal(dashboard.split(`id="${prefix}${suffix}"`).length, 2);
    }
  }
});

function fixture() {
  const active = new Set();
  const destinations = [];
  let resume;
  class Context {
    state = "running";
    sampleRate = 8000;
    currentTime = 0;
    destination = {};
    constructor() {
      destinations.push(this);
    }
    createBuffer(_channels, frames) {
      const samples = new Float32Array(frames);
      return { getChannelData: () => samples };
    }
    createBufferSource() {
      return {
        connect(gain) { this.gain = gain; },
        disconnect() {},
        start() { active.add(this); },
        stop() { active.delete(this); },
      };
    }
    createGain() {
      return {
        connect() {},
        disconnect() {},
        gain: { value: 0, setTargetAtTime(value) { this.value = value; } },
      };
    }
    resume() {
      return new Promise((resolve) => {
        resume = () => { this.state = "running"; resolve(); };
      });
    }
    async close() { this.state = "closed"; }
  }
  return {
    active,
    destinations,
    resume: () => resume(),
    audio: soundscape.createFocusSoundscapeAudio({ AudioContext: Context }),
  };
}

test("legacy mix keeps both source choices and volumes without persisting playback", () => {
  let value = JSON.stringify({ version: 1, kind: "ambient_rain", volume: 0.6 });
  const storage = {
    getItem: () => value,
    setItem: (_key, saved) => { value = saved; },
  };
  const settings = soundscape.loadFocusSoundscapeSettings(storage);
  assert.deepEqual(settings, {
    version: 2,
    environment: { source: "window_rain", volume: 0.6 },
    music: { source: "ambient_music", volume: 0.6 },
  });
  settings.environment.volume = 0.2;
  settings.music.source = "soft_keys";
  settings.music.playing = true;
  assert.equal(soundscape.saveFocusSoundscapeSettings(settings, storage), true);
  assert.deepEqual(soundscape.loadFocusSoundscapeSettings(storage), {
    version: 2,
    environment: { source: "window_rain", volume: 0.2 },
    music: { source: "soft_keys", volume: 0.6 },
  });
});

test("removed environment selections resolve to their replacements", () => {
  for (const [oldSource, source] of [
    ["white_noise", "brown_noise"], ["rain", "window_rain"], ["insects", "night_garden"],
  ]) {
    const settings = soundscape.normalizeFocusSoundscapeSettings({
      version: 2, environment: { source: oldSource, volume: 0.42 },
    });
    assert.deepEqual(settings.environment, { source, volume: 0.42 });
  }
});

test("native audio graph mixes independent sources, gains and lifecycles", async () => {
  const { active, audio, destinations } = fixture();
  assert.equal(await audio.start("environment", "window_rain", 0.4), true);
  const [rain] = active;
  assert.equal(await audio.start("music", "ambient_music", 0.5), true);
  const [, music] = active;
  assert.equal(destinations.length, 1);
  assert.notEqual(rain.gain, music.gain);
  audio.setVolume("environment", 0);
  assert.equal(rain.gain.gain.value, 0);
  assert.equal(music.gain.gain.value, 0.11);
  for (const source of ENVIRONMENT_CHOICES) {
    assert.equal(await audio.start("environment", source, 0.3), true);
    const environment = [...active].find((node) => node !== music);
    const samples = environment.buffer.getChannelData(0);
    assert.ok(samples.some((sample) => sample !== 0));
    assert.ok(samples.every((sample) => Number.isFinite(sample)));
    assert.equal(active.size, 2);
    assert.ok(active.has(music));
  }
  audio.stop("environment");
  assert.deepEqual([...active], [music]);
  for (const track of MUSIC_CHOICES) {
    assert.equal(await audio.start("music", track, 0.25), true);
    const [selectedTrack] = active;
    assert.notEqual(selectedTrack, music);
    const samples = selectedTrack.buffer.getChannelData(0);
    const secondsPerBar = track === "gentle_melody" ? 3 : track === "soft_lofi" ? 3.2 : 4;
    const phraseFrames = Math.round(4 * secondsPerBar * destinations[0].sampleRate);
    assert.equal(selectedTrack.loop, true);
    assert.equal(samples.length, 3 * phraseFrames, track);
    for (const phrase of [0, 1, 2]) {
      assert.ok(samples.subarray(phrase * phraseFrames, (phrase + 1) * phraseFrames)
        .some((sample) => sample !== 0), track);
    }
    const probe = Math.round(destinations[0].sampleRate * 0.3);
    assert.notDeepEqual(samples.subarray(probe, probe + 512),
      samples.subarray(phraseFrames + probe, phraseFrames + probe + 512), track);
    if (track === "gentle_flute") {
      const rate = destinations[0].sampleRate;
      assert.ok(samples.subarray(rate, Math.floor(1.2 * rate)).every((sample) => sample === 0));
    }
    assert.ok(samples.every((sample) => Math.abs(sample) < 1), track);
    if (!["sparse_piano", "gentle_flute"].includes(track)) {
      const rate = destinations[0].sampleRate;
      const barFrames = secondsPerBar * rate;
      for (let boundary = 0; boundary < samples.length; boundary += barFrames) {
        for (const start of [boundary - rate / 20, boundary]) {
          const frames = rate / 20;
          const offset = (start + samples.length) % samples.length;
          const window = samples.subarray(offset, offset + frames);
          const rms = Math.sqrt(window.reduce((sum, value) => sum + value ** 2, 0) / frames);
          assert.ok(rms > 0.006, `${track} at frame ${offset}: ${rms}`);
        }
      }
    }
    if (track === "sparse_piano") {
      const rate = destinations[0].sampleRate;
      assert.ok(samples.subarray(Math.round(23.8 * rate), 24 * rate).every((sample) => sample === 0));
    }
  }
  await audio.destroy();
  assert.equal(active.size, 0);
  assert.equal(destinations[0].state, "closed");
});

test("stopping a layer during browser unlock prevents late playback", async () => {
  const { active, audio, destinations, resume } = fixture();
  await audio.start("music", "soft_keys", 0.3);
  destinations[0].state = "suspended";
  const starting = audio.start("environment", "fire", 0.2);
  audio.stop("environment");
  resume();
  assert.equal(await starting, false);
  assert.equal(active.size, 1);
  await audio.destroy();
});

test("window rain has sharper transients than the stream and isolated sounds leave silence", async () => {
  const { audio, active } = fixture();
  const random = Math.random;
  let seed;
  Math.random = () => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 2 ** 32;
  };
  async function measure(source) {
    seed = 121;
    assert.equal(await audio.start("environment", source, 1), true);
    const samples = [...active][0].buffer.getChannelData(0);
    const peaks = [];
    let energy = 0;
    let peak = 0;
    for (let i = 0; i < samples.length; i += 1) {
      energy += samples[i] ** 2;
      peak = Math.max(peak, Math.abs(samples[i]));
      if ((i + 1) % 800 === 0) {
        peaks.push(peak);
        peak = 0;
      }
    }
    peaks.sort((a, b) => a - b);
    return {
      crest: peaks.at(-1) / Math.sqrt(energy / samples.length),
      silentWindows: peaks.filter((value) => value === 0).length,
    };
  }
  try {
    const rain = await measure("window_rain");
    const stream = await measure("gentle_stream");
    assert.ok(rain.crest > stream.crest * 1.15, JSON.stringify({ rain, stream }));
    for (const source of ["fire", "leaf_wind", "night_garden", "wind_chimes"]) {
      const result = await measure(source);
      assert.ok(result.silentWindows >= 10, source);
      assert.ok(Number.isFinite(result.crest), source);
    }
  } finally {
    Math.random = random;
    await audio.destroy();
  }
});

test("dashboard controls restore both preferences without playing and keep controls independent", async () => {
  const makeControl = () => Object.assign(new EventTarget(), { value: "", textContent: "" });
  const elementIds = ["focusEnvironment", "focusMusic"].flatMap((prefix) =>
    ["Source", "Volume", "VolumeValue", "Toggle", "Status"].map((suffix) => prefix + suffix));
  elementIds.push("focusSoundPreset", "focusSoundPresetPlay");
  const elements = new Map(elementIds.map((id) => [id, makeControl()]));
  const options = {
    getElement: (id) => elements.get(id),
    loadSettings: () => ({
      version: 2,
      environment: { source: "insects", volume: 0.45 },
      music: { source: "soft_keys", volume: 0.15 },
    }),
    windowRef: new EventTarget(),
  };
  const calls = [];
  const controller = soundscape.createFocusSoundscapeController({
    ...options,
    saveSettings(value) { calls.push(structuredClone(value)); return true; },
    audio: {
      supported: true,
      async start(...args) { calls.push(["start", ...args]); return true; },
      stop(layer) { calls.push(["stop", layer]); },
      setVolume(...args) { calls.push(["volume", ...args]); },
      async destroy() {},
    },
  });
  const emit = (name, event) => elements.get(name).dispatchEvent(new Event(event));
  assert.equal(controller.initialize(), true);
  assert.equal(elements.get("focusEnvironmentSource").value, "night_garden");
  assert.equal(elements.get("focusMusicVolume").value, "15");
  assert.deepEqual(calls, []);
  emit("focusEnvironmentToggle", "click");
  emit("focusMusicToggle", "click");
  await Promise.resolve();
  assert.equal(elements.get("focusMusicStatus").textContent, "Đang phát.");
  assert.deepEqual(calls.splice(0), [
    ["start", "environment", "night_garden", 0.45],
    ["start", "music", "soft_keys", 0.15],
  ]);
  elements.get("focusEnvironmentVolume").value = "0";
  emit("focusEnvironmentVolume", "input");
  emit("focusEnvironmentVolume", "change");
  emit("focusEnvironmentToggle", "click");
  assert.deepEqual(calls, [
    ["volume", "environment", 0],
    { version: 2, environment: { source: "night_garden", volume: 0 }, music: { source: "soft_keys", volume: 0.15 } },
    ["stop", "environment"],
  ]);
  assert.equal(elements.get("focusMusicToggle").textContent, "Dừng nhạc nền");
  calls.length = 0;
  assert.equal(elements.get("focusSoundPresetPlay").disabled, true);
  elements.get("focusSoundPreset").value = "reading";
  emit("focusSoundPreset", "change");
  assert.equal(elements.get("focusSoundPresetPlay").disabled, false);
  assert.deepEqual(calls, []);
  emit("focusSoundPresetPlay", "click");
  assert.deepEqual(calls.slice(0, 2), [
    ["start", "environment", "window_rain", 0.28],
    ["start", "music", "sparse_piano", 0.38],
  ]);
  assert.equal(elements.get("focusEnvironmentVolume").value, "28");
  assert.equal(elements.get("focusMusicSource").value, "sparse_piano");
  options.windowRef.dispatchEvent(new Event("pagehide"));
  assert.deepEqual(calls.slice(-2), [["stop", "environment"], ["stop", "music"]]);
  assert.equal(controller.destroy(), true);

  const unsupported = soundscape.createFocusSoundscapeController({
    ...options, audio: soundscape.createFocusSoundscapeAudio({}),
  });
  assert.equal(unsupported.initialize(), true);
  assert.ok(elements.get("focusEnvironmentToggle").disabled);
  assert.ok(elements.get("focusMusicToggle").disabled);
  unsupported.destroy();
});
