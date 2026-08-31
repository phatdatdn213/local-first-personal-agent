import { readFile } from "node:fs/promises";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

export async function loadApprovalRuntime() {
  const viewSource = await readFile(
    new URL("../../src/interfaces/static/js/approval-view.js", import.meta.url),
    "utf8",
  );
  const controllerSource = (
    await readFile(
      new URL(
        "../../src/interfaces/static/js/approval-controller.js",
        import.meta.url,
      ),
      "utf8",
    )
  ).replace('"./approval-view.js"', JSON.stringify(dataModule(viewSource)));
  const voiceStateSource = await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-approval-state.js",
      import.meta.url,
    ),
    "utf8",
  );
  const voiceBridgeSource = await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-approval-bridge.js",
      import.meta.url,
    ),
    "utf8",
  );
  let runtimeSource = await readFile(
    new URL(
      "../../src/interfaces/static/js/approval-runtime.js",
      import.meta.url,
    ),
    "utf8",
  );
  const replacements = new Map([
    ['"./api.js"', stub("export const api = async () => { throw new Error('api not injected'); };")],
    ['"./approval-controller.js"', JSON.stringify(dataModule(controllerSource))],
    ['"./auth.js"', stub("export const handleApiFailure = () => false;")],
    ['"./feedback.js"', stub("export const showToast = () => {};")],
    [
      '"./session.js"',
      stub("export const rememberActiveSession = () => {}; export const resetActiveSession = () => {};"),
    ],
    ['"./state.js"', stub("export const state = {}; ")],
    ['"./voice-approval-state.js"', JSON.stringify(dataModule(voiceStateSource))],
    ['"./voice-approval-bridge.js"', JSON.stringify(dataModule(voiceBridgeSource))],
  ]);
  for (const [specifier, replacement] of replacements) {
    runtimeSource = runtimeSource.replace(specifier, replacement);
  }
  return import(dataModule(runtimeSource));
}
