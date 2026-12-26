import assert from "node:assert/strict";
import { test } from "node:test";

import { suggestQuestions } from "./chat-suggestions.ts";

const genes = (...names: (string | null)[]) => names.map((gene) => ({ gene }));
const COUNTS = ["How many variants passed QC?", "How many variants are shortlisted?"];

test("suggestions use the best ranked gene and another gene that has papers", () => {
  assert.deepEqual(suggestQuestions(genes("TP53", null, "MLH1", "BRCA1"), ["TP53", "BRCA1"]), [
    "What is known about the TP53 variant?",
    "Which papers discuss BRCA1?",
    ...COUNTS,
  ]);
});

test("papers are only offered for a gene that has some", () => {
  assert.deepEqual(suggestQuestions(genes("PKD1"), []), ["What is known about the PKD1 variant?", ...COUNTS]);
  assert.equal(suggestQuestions(genes("CFTR"), ["CFTR"])[1], "Which papers discuss CFTR?");
});

test("without a usable gene only the counts are left", () => {
  assert.deepEqual(suggestQuestions([], []), COUNTS);
  assert.deepEqual(suggestQuestions(genes(null, "", "BRCA1;NBR2"), ["BRCA1;NBR2"]), COUNTS);
});

test("no suggestion is about diagnosis, risk or treatment", () => {
  for (const question of [...suggestQuestions(genes("TP53"), ["MLH1"]), ...suggestQuestions([], [])]) {
    assert.doesNotMatch(question, /diagnos|prognos|treat|therap|cure|medic|drug|dos(e|age)|surger|risk|\b(I|my|patient)\b/i);
  }
});
