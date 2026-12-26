import assert from "node:assert/strict";
import { test } from "node:test";

import { countVariants } from "./format.ts";

test("one variant is singular, every other count is plural", () => {
  assert.deepEqual([0, 1, 2, 1234].map(countVariants), ["0 variants", "1 variant", "2 variants", "1,234 variants"]);
});
