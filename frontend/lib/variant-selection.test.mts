import assert from "node:assert/strict";
import { test } from "node:test";

import { visibleVariant } from "./variant-selection.ts";

const first = { id: "first" };
const selected = { id: "selected" };

test("keeps a selected variant when it is visible", () => {
  assert.equal(visibleVariant([first, selected], selected.id), selected);
});

test("falls back to a visible variant when the selected variant is filtered out", () => {
  assert.equal(visibleVariant([first], selected.id), first);
});

test("leaves the drawer empty when filters match no variants", () => {
  assert.equal(visibleVariant([], selected.id), undefined);
});
