import assert from "node:assert/strict";
import { test } from "node:test";

import { igvConfig, locus } from "./genome-view.ts";

const dna = "A".repeat(50) + "C" + "G".repeat(50);
const window = { genome_build: "GRCh38", chrom: "17", start: 1000, end: 1100, chrom_length: 83257441, dna };
const snv = { pos: 1050, ref: "C", alt: "T" };

test("IGV gets the DNA at its real position and downloads nothing", () => {
  const config = igvConfig(window, snv);
  assert.equal(config.loadDefaultGenomes, false);
  const [kind, body] = config.reference.fastaURL.split(",");
  assert.equal(kind, "data:text/plain;base64");
  assert.equal(atob(body), `>chr17:1000-1100 @len=83257441\n${dna}\n`);
  assert.equal(config.locus, "chr17:1000-1100");
  assert.doesNotMatch(JSON.stringify(config), /https?:/);
});

test("the mark covers the bases of REF, counted from 0 without the end", () => {
  const mark = (place: typeof snv) => {
    const { name, start, end } = igvConfig(window, place).tracks[0].features[0];
    return [name, start, end];
  };
  assert.deepEqual(mark(snv), ["C>T", 1049, 1050]);
  assert.deepEqual(mark({ pos: 1050, ref: "CGG", alt: "C" }), ["CGG>C", 1049, 1052]);
  // Longer than the DNA we have: cut at its end, and a short name.
  assert.deepEqual(mark({ pos: 1050, ref: "C" + "G".repeat(80), alt: "C" }), ["CGGGGG…>C", 1049, 1100]);
});

test("the close-up is 10 bp on each side and stays inside the DNA we have", () => {
  assert.equal(locus(window, snv, true), "chr17:1040-1060");
  assert.equal(locus({ ...window, chrom: "MT", start: 1, end: 55 }, { ...snv, pos: 5 }, true), "chrMT:1-15");
});
