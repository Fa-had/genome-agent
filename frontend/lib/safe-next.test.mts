import assert from "node:assert/strict";
import { test } from "node:test";

import { safeNext } from "./safe-next.ts";

test("keeps a path inside the app, with its query and hash", () => {
  for (const path of ["/", "/fasta", "/jobs/1/variants?variant=2&x=//a#top"]) assert.equal(safeNext(path), path);
});

test("sends everything else to the dashboard", () => {
  const bad = [
    null, "", "fasta", "//evil.example", "/\\evil.example", "\\\\evil.example", "/\t/evil.example", "/\n/evil.example",
    "\t//evil.example", " //evil.example", "/\\\\evil.example", "///evil.example", "/.//evil.example", "/x/..//evil.example",
    "/%2e//evil.example", "https://evil.example", "https:evil.example", "javascript:alert(1)", "http://[",
  ];
  for (const next of bad) assert.equal(safeNext(next), "/", JSON.stringify(next));
});
