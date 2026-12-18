// Run with: npm run test:unit   (Node's built-in test runner, no extra packages)
import assert from "node:assert/strict";
import { test } from "node:test";

import { align, differencesCsv, parseFasta } from "./fasta.ts";

const A = "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCT"; // the design's example, 51 bp

test("one substitution and one 3 bp deletion are reported as exactly two differences", () => {
  let b = A.slice(0, 26) + "G" + A.slice(27); // position 27: A -> G
  b = b.slice(0, 44) + b.slice(47); // delete positions 45-47
  const r = align(A, b);
  assert.equal(r.columns, 51);
  assert.equal(r.matches, 47);
  assert.equal((r.identity * 100).toFixed(1), "92.2");
  assert.deepEqual(r.differences, [
    { posA: "27", type: "Substitution", inA: "A", inB: "G" },
    { posA: "45–47", type: "Deletion", inA: "TAA", inB: "—" },
  ]);
  assert.equal(r.indels, 1); // one long gap, not several short ones
});

test("identical sequences have no differences", () => {
  const r = align(A, A);
  assert.equal(r.identity, 1);
  assert.deepEqual(r.differences, []);
});

test("an insertion is reported once, with its position in A", () => {
  const r = align("ACGTACGT", "ACGTTTACGT");
  assert.equal(r.differences.length, 1);
  assert.equal(r.differences[0].type, "Insertion");
  assert.equal(r.insertedBases, 2);
});

test("aligned rows always have the same length and keep every base", () => {
  for (const [x, y] of [["AAAA", "AAAAAA"], ["ACGTAC", "ACGAC"], ["GATTACA", "GCATGCT"], ["A", "T"], ["ACGT", "TTTTACGTTTT"]]) {
    const r = align(x, y);
    assert.equal(r.a.length, r.b.length);
    assert.equal(r.a.replaceAll("-", ""), x);
    assert.equal(r.b.replaceAll("-", ""), y);
  }
});

test("a longer pair: 3 substitutions, a 12 bp deletion and a 5 bp insertion", () => {
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const x = Array.from({ length: 2000 }, () => "ACGT"[Math.floor(rnd() * 4)]).join("");
  const y = x.split("");
  for (const p of [300, 900, 1500]) y[p] = y[p] === "A" ? "C" : "A";
  y.splice(1100, 12);
  y.splice(400, 0, ..."GGGGG");
  const r = align(x, y.join(""));
  assert.equal(r.substitutions, 3);
  assert.equal(r.indels, 2);
  assert.equal(r.deletedBases, 12);
  assert.equal(r.insertedBases, 5);
});

test("parseFasta reads the first record and rejects files without a header", () => {
  const p = parseFasta("x.fa", ">seq1 test\nACGT\nacgt\n>seq2\nTTTT\n");
  assert.deepEqual([p.records, p.seq, p.header], [2, "ACGTACGT", "seq1 test"]);
  assert.throws(() => parseFasta("bad.fa", "ACGT"), /no FASTA header/);
  assert.throws(() => parseFasta("bad.fa", ">s\nAC GT 12"), /not letters/);
});

test("the differences CSV has a header row", () => {
  const csv = differencesCsv([{ posA: "27", type: "Substitution", inA: "A", inB: "G" }]);
  assert.equal(csv, "position_in_A,type,in_A,in_B\n27,Substitution,A,G\n");
});
