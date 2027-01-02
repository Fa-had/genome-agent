import assert from "node:assert/strict";
import { test } from "node:test";

import { countVariants, qcLimits } from "./format.ts";

test("one variant is singular, every other count is plural", () => {
  assert.deepEqual([0, 1, 2, 1234].map(countVariants), ["0 variants", "1 variant", "2 variants", "1,234 variants"]);
});

test("QC limits are the job's own, and PASS only when it was required", () => {
  assert.equal(qcLimits({ pass_only: true, min_qual: 30, min_dp: 10 }), "PASS · QUAL ≥ 30 · DP ≥ 10");
  assert.equal(qcLimits({ pass_only: false, min_qual: 12.5, min_dp: 3 }), "QUAL ≥ 12.5 · DP ≥ 3");
});

test("a QC limit of 0 is shown as no check", () => {
  assert.equal(qcLimits({ pass_only: false, min_qual: 0, min_dp: 0 }), "QUAL not checked · DP not checked");
});
