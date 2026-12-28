import assert from "node:assert/strict";
import { test } from "node:test";

import { canCancel, isOver, stoppedDetail, stoppedTitle } from "./job-cancel.ts";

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

test("a job cancelled in the queue is not called stopped at step 1", () => {
  const step = "step 1, Read VCF";
  const queued = [{ message: "job queued" }, { message: "Cancelled by you" }];
  const started = [{ message: "job started (attempt 1)" }, ...queued];
  assert.equal(stoppedTitle("Cancelled by you", queued, step), "You cancelled the job before it started");
  assert.equal(stoppedTitle("Cancelled by you", started, step), "You cancelled the job at step 1, Read VCF");
  assert.equal(stoppedTitle("HTTP 503", started, step), "The job stopped at step 1, Read VCF");
});
