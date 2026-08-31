import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/knowledge-source-view.js",
    import.meta.url,
  ),
  "utf8",
);
const presenter = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("binds local claim references only to sources in the context pack", () => {
  const indexed = presenter.indexedLocalSources([
    { source_id: "source-1", title: "Một" },
    { source_id: "source-1", title: "Trùng" },
    { source_id: "", title: "Thiếu identity" },
    { source_id: "source-2", title: "Hai" },
  ]);

  assert.deepEqual(indexed.sources.map((item) => item.title), ["Một", "Hai"]);
  assert.deepEqual(
    presenter.boundSourceReferences(
      ["source-1", "outside-context", "source-1"],
      indexed.ids,
    ),
    ["source-1"],
  );
});

test("accepts only unique public HTTPS citations and rejects unsafe URLs", () => {
  const indexed = presenter.indexedPublicCitations([
    { citation_id: "c1", url: "https://example.com/source" },
    { citation_id: "c1", url: "https://example.com/duplicate" },
    { citation_id: "c2", url: "http://example.com/insecure" },
    { citation_id: "c3", url: "javascript:alert(1)" },
    { citation_id: "c4", url: "https://user:secret@example.com/private" },
  ]);

  assert.deepEqual(indexed.citations, [
    { citationId: "c1", url: "https://example.com/source" },
  ]);
  assert.deepEqual(
    presenter.boundSourceReferences(["c1", "c2", "missing"], indexed.ids),
    ["c1"],
  );
});
