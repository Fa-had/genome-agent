import assert from "node:assert/strict";
import { test } from "node:test";

import { afRows, chromRows, consequenceRows } from "./summary-stats.ts";

const total = (rows: { n: number }[]) => rows.reduce((sum, r) => sum + r.n, 0);

test("joint consequences are counted once, under their highest-scoring term", () => {
  assert.deepEqual(
    consequenceRows({
      "splice_region_variant&missense_variant": 2,
      missense_variant: 3,
      "intron_variant&non_coding_transcript_variant": 4,
      disruptive_inframe_deletion: 1,
    }),
    [
      { label: "missense", n: 5, highlight: true },
      { label: "intron", n: 4, highlight: false },
      { label: "inframe deletion", n: 1, highlight: true },
    ],
  );
});

test("a long consequence list keeps rare scored terms and its total", () => {
  const input = {
    intron_variant: 90, synonymous_variant: 80, intergenic_region: 70, upstream_gene_variant: 60,
    downstream_gene_variant: 50, "3_prime_UTR_variant": 40, "5_prime_UTR_variant": 30, unknown: 20, stop_gained: 1,
  };
  const rows = consequenceRows(input);
  assert.equal(rows.length, 8);
  assert.equal(total(rows), 441);
  assert.deepEqual(rows.find((r) => r.label === "stop gained"), { label: "stop gained", n: 1, highlight: true });
  assert.deepEqual(rows.at(-1), { label: "other", n: 50, highlight: false });
});

test("AF bins keep their order and include unknown frequencies", () => {
  const rows = afRows({ unknown: 4, "≥5%": 3, "0.1–<1%": 2 });
  assert.deepEqual(rows.map((r) => r.label), ["<0.1%", "0.1–<1%", "1–<5%", "≥5%", "unknown"]);
  assert.deepEqual(rows.map((r) => r.n), [0, 2, 0, 3, 4]);
  assert.deepEqual(rows.map((r) => r.highlight), [true, true, false, false, false]);
});

test("chromosomes are zero-filled and other contigs stay in the total", () => {
  const rows = chromRows({
    "2": { count: 5, shortlisted: 1 },
    MT: { count: 2, shortlisted: 0 },
    alt_contig: { count: 1, shortlisted: 0 },
  });
  assert.equal(rows.length, 25);
  assert.deepEqual(rows[0], { c: "1", n: 0, s: false });
  assert.deepEqual(rows[1], { c: "2", n: 5, s: true });
  assert.deepEqual(rows.at(-1), { c: "Other", n: 3, s: false });
  assert.equal(total(rows), 8);
});

test("a job without variants gives charts that add up to zero", () => {
  assert.deepEqual([consequenceRows({}), afRows({}), chromRows({})].map(total), [0, 0, 0]);
});
