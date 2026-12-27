import assert from "node:assert/strict";
import { test } from "node:test";

import { canCancel, isOver, stoppedDetail } from "./job-cancel.ts";

test("only queued and running jobs show the Cancel button", () => {
  for (const state of ["queued", "running"]) assert.equal(canCancel(state), true);
  for (const state of ["done", "failed"]) assert.equal(canCancel(state), false);
});

test("the page reloads after a cancel and when the job was already over, not after an error", () => {
  for (const status of [200, 409]) assert.equal(isOver(status), true);
  for (const status of [0, 401, 403, 404, 429, 500]) assert.equal(isOver(status), false);
});

test("a cancelled step does not say Failed", () => {
  assert.equal(stoppedDetail("Cancelled by you"), "Cancelled by you");
  assert.equal(stoppedDetail("HTTP 503"), "Failed: HTTP 503");
  assert.equal(stoppedDetail(null), "Failed: see the log");
});
