import assert from "node:assert/strict";
import { test } from "node:test";

import { chatText, claimText, clinvarLabel, consequenceTerms, explainNote, flagLabels, plainHyphens, reviewStars, scoreLabel } from "./variant-display.ts";

test("the score breakdown says when the variant is not in gnomAD", () => {
  assert.equal(scoreLabel("rarity", null), "rarity (not in gnomAD)");
  assert.equal(scoreLabel("rarity", null, ["gnomad not checked"]), "rarity (gnomAD not checked)");
  assert.equal(scoreLabel("rarity", 0), "rarity");
  assert.equal(scoreLabel("consequence", null), "consequence");
});

test("AI sentences show ClinVar terms in plain words and normal hyphens", () => {
  assert.equal(
    claimText("Likely_pathogenic (criteria_provided,_multiple_submitters,_no_conflicts), stop\u2011gained."),
    "Likely pathogenic (criteria provided, multiple submitters, no conflicts), stop-gained.",
  );
  const names = "NM_000350.3:c.12_14del in ABCA4";
  assert.equal(claimText(names), names);
});

test("a paper title in the chat keeps its words, an AI sentence gets plain ones", () => {
  const paper = "“The snake_case_tool for stop\u2011gained” Some Journal, 2024.";
  assert.equal(chatText(paper), paper);
  assert.equal(chatText("ClinVar lists it as Likely_pathogenic."), "ClinVar lists it as Likely pathogenic.");
});

test("the report only gets normal hyphens, so file names keep their underscores", () => {
  assert.equal(plainHyphens("my_file.vcf stop\u2010gained"), "my_file.vcf stop-gained");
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

test("review stars follow ClinVar's review status", () => {
  assert.equal(reviewStars("practice_guideline"), 4);
  assert.equal(reviewStars("reviewed_by_expert_panel"), 3);
  assert.equal(reviewStars("criteria_provided,_multiple_submitters,_no_conflicts"), 2);
  assert.equal(reviewStars("criteria_provided,_single_submitter"), 1);
  assert.equal(reviewStars("criteria_provided,_conflicting_classifications"), 1);
  for (const none of ["no_assertion_criteria_provided", "", null]) assert.equal(reviewStars(none), 0);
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
