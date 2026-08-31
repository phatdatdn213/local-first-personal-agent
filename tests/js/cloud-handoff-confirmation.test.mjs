import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-confirmation.js",
    import.meta.url,
  ),
  "utf8",
);
const confirmationGuard = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class FakeForm {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(name, listener) {
    this.listeners.set(name, listener);
  }

  dispatch(name, target = {}) {
    this.listeners.get(name)?.({ target });
  }
}

function fixture() {
  const form = new FakeForm();
  const confirmation = { checked: true };
  let invalidations = 0;
  confirmationGuard.bindPublicConfirmationGuard({
    form,
    confirmation,
    onInvalidated: () => {
      invalidations += 1;
    },
  });
  return {
    form,
    confirmation,
    invalidations: () => invalidations,
  };
}

test("editing any current or future form field invalidates PUBLIC confirmation", () => {
  const current = fixture();
  current.form.dispatch("input", { id: "futureDynamicField" });
  assert.equal(current.confirmation.checked, false);
  assert.equal(current.invalidations(), 1);
});

test("changes invalidate once while confirmation changes do not self-invalidate", () => {
  const current = fixture();
  current.form.dispatch("change", current.confirmation);
  assert.equal(current.confirmation.checked, true);
  assert.equal(current.invalidations(), 0);

  current.form.dispatch("change", { id: "cloudWorkflow" });
  current.form.dispatch("change", { id: "researchPurpose" });
  assert.equal(current.confirmation.checked, false);
  assert.equal(current.invalidations(), 1);
});

test("requires an event-capable form and confirmation checkbox", () => {
  assert.throws(
    () =>
      confirmationGuard.bindPublicConfirmationGuard({
        form: null,
        confirmation: { checked: false },
      }),
    /requires a form and checkbox/,
  );
});
