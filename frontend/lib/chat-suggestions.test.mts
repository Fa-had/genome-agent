import assert from "node:assert/strict";
import { test } from "node:test";

import { suggestQuestions } from "./chat-suggestions.ts";

const genes = (...names: (string | null)[]) => names.map((gene) => ({ gene }));
const COUNTS = ["How many variants passed QC?", "How many variants are shortlisted?"];

test("suggestions use the two best ranked genes of the job", () => {
  assert.deepEqual(suggestQuestions(genes("TP53", null, "TP53", "MLH1", "BRCA1")), [
    "What is known about the TP53 variant?",
    "Which papers discuss MLH1?",
    ...COUNTS,
  ]);
});

test("one gene is used twice, and without a usable gene only the counts are left", () => {
  assert.equal(suggestQuestions(genes("CFTR"))[1], "Which papers discuss CFTR?");
  assert.deepEqual(suggestQuestions([]), COUNTS);
  assert.deepEqual(suggestQuestions(genes(null, "", "BRCA1;NBR2")), COUNTS);
});

test("no suggestion is about diagnosis, risk or treatment", () => {
  for (const question of [...suggestQuestions(genes("TP53", "MLH1")), ...suggestQuestions([])]) {
    assert.doesNotMatch(question, /diagnos|prognos|treat|therap|cure|medic|drug|dos(e|age)|surger|risk|\b(I|my|patient)\b/i);
  }
});
