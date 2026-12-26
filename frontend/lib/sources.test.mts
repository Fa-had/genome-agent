import assert from "node:assert/strict";
import { test } from "node:test";

import { parseSource, sourceKind } from "./sources.ts";

test("PMID links to the PubMed page", () => {
  assert.deepEqual(parseSource("PMID:12345678"), {
    label: "PMID 12345678",
    url: "https://pubmed.ncbi.nlm.nih.gov/12345678/",
  });
});

test("VCV links to the ClinVar variation page without leading zeros", () => {
  const url = "https://www.ncbi.nlm.nih.gov/clinvar/variation/12345/";
  assert.deepEqual(parseSource("VCV:000012345"), { label: "VCV000012345", url });
  assert.equal(parseSource("VCV000012345").url, url); // as stored in annotations
  assert.equal(parseSource("VCV:000012345.3").url, url); // version suffix
});

test("malformed or unknown IDs get no link", () => {
  for (const id of ["PMID:", "PMID:abc", "VCV:", "VCV:000", "VCV:abc", "OTHER:1"]) {
    assert.equal(parseSource(id).url, null, id);
  }
});

test("a source says what it is, with or without the colon", () => {
  const ids = ["PMID:1", "VCV:000012345", "VCV000012345", "UNIPROT:P38398", "RS:123", "OTHER:1", ""];
  assert.deepEqual(ids.map(sourceKind), [
    "PubMed paper", "ClinVar record", "ClinVar record", "UniProt entry", "dbSNP record", "", "",
  ]);
});
