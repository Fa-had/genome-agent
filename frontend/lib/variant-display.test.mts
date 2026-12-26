import assert from "node:assert/strict";
import { test } from "node:test";

import { clinvarLabel, consequenceTerms, explainNote, flagLabels, scoreLabel } from "./variant-display.ts";

test("the score breakdown says when the variant is not in gnomAD", () => {
  assert.equal(scoreLabel("rarity", null), "rarity (not in gnomAD)");
  assert.equal(scoreLabel("rarity", 0), "rarity");
  assert.equal(scoreLabel("consequence", null), "consequence");
});

test("the AI note shows only when the shortlist is longer than what the AI explains", () => {
  const note = "AI explanations are for the top 10 shortlisted variants.";
  assert.equal(explainNote({ shortlisted: 20, explain_top: 10 }), note);
  assert.equal(explainNote({ shortlisted: 10, explain_top: 10 }), null);
  assert.equal(explainNote(null), null);
});

test("ClinVar labels preserve supplied significance and distinguish missing data", () => {
  assert.equal(clinvarLabel("Pathogenic", "VCV000015333"), "Pathogenic");
  assert.equal(clinvarLabel("Uncertain_significance", "VCV000015333"), "Uncertain (VUS)");
  assert.equal(clinvarLabel("Benign/Likely_benign", null), "Benign/Likely benign");
  assert.equal(clinvarLabel(null, "VCV000015333"), "Significance unavailable");
  assert.equal(clinvarLabel(null, null), "No ClinVar record");
});

test("consequence filter lists the individual terms accepted by the API", () => {
  assert.deepEqual(consequenceTerms(["splice_region_variant&missense_variant", "missense_variant", "unknown"]),
    ["missense_variant", "splice_region_variant"]);
});

test("flag labels accept a list or an on/off object", () => {
  assert.deepEqual(flagLabels(["rare_variant", 3]), ["rare variant"]);
  assert.deepEqual(flagLabels({ rare_variant: true, low_quality: false }), ["rare variant"]);
  assert.deepEqual(flagLabels(null), []);
});
