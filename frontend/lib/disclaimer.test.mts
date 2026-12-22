import assert from "node:assert/strict";
import { test } from "node:test";

import { DISCLAIMER, DISCLAIMER_SHORT } from "../components/disclaimer-text.ts";

test("the disclaimer wording is fixed, and the short version starts the full one", () => {
  assert.equal(DISCLAIMER, "Research use only. Not a diagnostic tool.");
  assert.equal(DISCLAIMER_SHORT, "Research use only");
});
