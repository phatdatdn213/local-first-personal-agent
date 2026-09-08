import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/actions.js",
    import.meta.url,
  ),
  "utf8",
);
const calls = [];
const apiUrl = dataModule(`
  export async function api(path, options) {
    globalThis.__phase31ActionCalls.push([path, options]);
    return { proposal_id: "proposal-1" };
  }
`);
globalThis.__phase31ActionCalls = calls;
const actions = await import(dataModule(
  rawSource.replace(
    '"../../api.js?v=20260902-hybrid-storage-1"',
    JSON.stringify(apiUrl),
  ),
));

test("Today action port stages only an explicit Todo proposal", async () => {
  const proposal = {
    kind: "todo",
    payload: {
      client_request_id: "secretary-suggestion:abc",
      title: "Bước tiếp theo",
    },
  };
  await actions.stageSecretarySuggestion(proposal);
  assert.deepEqual(calls, [["/secretary/proposals/todo", {
    method: "POST",
    omitSession: true,
    body: JSON.stringify(proposal.payload),
  }]]);
  assert.throws(
    () => actions.stageSecretarySuggestion({ kind: "project", payload: {} }),
    /không hợp lệ/u,
  );
});
