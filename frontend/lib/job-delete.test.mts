import assert from "node:assert/strict";
import { test } from "node:test";

import { canDelete, isDeleted, withoutDeleted } from "./job-delete.ts";

test("only finished or failed jobs can be deleted", () => {
  assert.equal(canDelete("done"), true);
  assert.equal(canDelete("failed"), true);
  assert.equal(canDelete("queued"), false);
  assert.equal(canDelete("running"), false);
});

test("a row is removed only when the job is really gone", () => {
  assert.equal(isDeleted(204), true);
  assert.equal(isDeleted(404), true);
  for (const status of [401, 403, 409, 500]) assert.equal(isDeleted(status), false);
});

test("a deleted job stays hidden and the other rows keep their order", () => {
  const jobs = [{ id: "a" }, { id: "b" }, { id: "c" }];
  assert.deepEqual(withoutDeleted(jobs, new Set(["b"])), [{ id: "a" }, { id: "c" }]);
  assert.deepEqual(withoutDeleted(jobs, new Set()), jobs);
});
