import assert from "node:assert/strict";
import { test } from "node:test";

import { nameForFile, settingsProblem } from "./new-analysis.ts";

test("the name follows the file until the user types one", () => {
  assert.equal(nameForFile("", "", "empty.vcf"), "empty");
  assert.equal(nameForFile("empty", "empty", "good.vcf.gz"), "good");
  assert.equal(nameForFile("My panel", "empty", "good.vcf"), "My panel");
});

test("a wrong QC setting names the field and its limits", () => {
  const fine = { minQual: "30", minDp: "10", shortlist: "20" };
  const limits = [fine, { ...fine, minQual: "30.5" }, { minQual: "", minDp: "", shortlist: "" }, { ...fine, shortlist: "100" }];
  for (const settings of limits) assert.equal(settingsProblem(settings), null);
  for (const shortlist of ["500", "0", "2.5", "1e1"]) {
    assert.equal(settingsProblem({ ...fine, shortlist }), "Shortlist size must be a whole number from 1 to 100.");
  }
  assert.match(settingsProblem({ ...fine, minQual: "-1" })!, /^Min QUAL/);
  assert.match(settingsProblem({ ...fine, minDp: "1.5" })!, /^Min depth/);
});
