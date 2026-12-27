import assert from "node:assert/strict";
import { test } from "node:test";

import { clinvarLabel, consequenceTerms, flagLabels } from "./variant-display.ts";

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
