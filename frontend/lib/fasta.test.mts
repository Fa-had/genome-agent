// Run with: npm run test:unit   (Node's built-in test runner, no extra packages)
import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiClientError } from "./api/errors.ts";
import { compareErrorMessage, differencesCsv, positionLabel, runs, type Difference } from "./fasta.ts";

const SUB: Difference = { type: "substitution", start: 27, end: 27, in_a: "A", in_b: "G" };
const DEL: Difference = { type: "deletion", start: 45, end: 47, in_a: "TAA", in_b: "" };
const INS: Difference = { type: "insertion", start: 7, end: 7, in_a: "", in_b: "CC" };

test("positions: one base, a range, and an insertion after a base or before the first one", () => {
  assert.deepEqual([SUB, DEL, INS, { ...INS, start: 0, end: 0 }].map(positionLabel), ["27", "45–47", "after 7", "before 1"]);
});

test("the CSV has a header row and one row per difference", () => {
  assert.equal(
    differencesCsv([SUB, DEL, INS]),
    "position_in_A,type,in_A,in_B\n27,substitution,A,G\n45-47,deletion,TAA,\nafter 7,insertion,,CC\n",
  );
  assert.equal(differencesCsv([]), "position_in_A,type,in_A,in_B\n");
});

test("runs groups neighbouring columns and keeps every base", () => {
  const r = runs("ACGT-AC", "ACCTGA-");
  assert.deepEqual(r.map((x) => x.kind), ["match", "substitution", "match", "gap", "match", "gap"]);
  assert.equal(r.map((x) => x.a).join(""), "ACGT-AC");
  assert.equal(r.map((x) => x.b).join(""), "ACCTGA-");
});

test("errors name the file, the line and the real limit", () => {
  const bad = new ApiClientError(400, "INVALID_INPUT", "Sequence B: 'E' is not a DNA letter", 3);
  assert.equal(compareErrorMessage(bad), "Sequence B: 'E' is not a DNA letter (line 3 of the file).");
  const long = new ApiClientError(413, "FILE_TOO_LARGE", "Sequence A: The sequence has 10,001 bp. The limit is 10,000 bp");
  assert.match(compareErrorMessage(long), /limit is 10,000 bp\.$/);
  assert.match(compareErrorMessage(new ApiClientError(401, "NOT_AUTHENTICATED", "x")), /Log in again/);
  assert.match(compareErrorMessage(new TypeError("failed")), /Could not reach the server/);
});
