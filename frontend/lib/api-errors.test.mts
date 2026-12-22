import assert from "node:assert/strict";
import { test } from "node:test";

import { toApiError } from "./api/errors.ts";
import { runQuestion } from "./chat-ask.ts";

test("the reason of a 429 is read from the API's answer and reaches the chat message", async () => {
  // Wording the message fallback does not know, so only the field can decide.
  const err = toApiError(429, { error: { code: "RATE_LIMITED", message: "New wording.", line: null, reason: "busy" } });
  assert.deepEqual([err.status, err.code, err.message, err.reason], [429, "RATE_LIMITED", "New wording.", "busy"]);
  const { problem } = await runQuestion("q1", "Why?", () => { throw err; }, () => {}, () => "described");
  assert.equal(problem, "Please wait for the current answer to finish.");
});

test("an error without a reason, or without the API's shape, still works", () => {
  assert.equal(toApiError(429, { error: { code: "RATE_LIMITED", message: "Wait." } }).reason, undefined);
  assert.equal(toApiError(502, "<html>").code, "UNKNOWN");
});
