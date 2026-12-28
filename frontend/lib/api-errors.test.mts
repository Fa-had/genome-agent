import assert from "node:assert/strict";
import { test } from "node:test";

import { canRetry, errorPageFor, pollAgain, retryingMessage, toApiError } from "./api/errors.ts";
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

test("polling goes on after a lost connection or server error, not after a refusal", () => {
  assert.deepEqual([0, 429, 500, 502].map(canRetry), [true, true, true, true]);
  assert.deepEqual([401, 403, 404, 422].map(canRetry), [false, false, false, false]);
});

test("only a job that is still changing is polled again, also when a load just failed", () => {
  assert.equal(pollAgain(true), true);
  assert.equal(pollAgain(true, 0), true); // e.g. back on a page with old data while the server is down
  assert.equal(pollAgain(true, 503), true);
  assert.equal(pollAgain(true, 401), false);
  assert.equal(pollAgain(false), false);
  assert.equal(pollAgain(false, 0), false); // nothing loaded yet: the page shows a Retry button instead
});

test("each status opens the right error page", () => {
  assert.deepEqual([0, 401, 403, 404].map(errorPageFor), [0, 401, 403, 404]);
  assert.deepEqual([422, 429, 500, 502].map(errorPageFor), [404, 500, 500, 500]);
});

test("only a failed connection is called a lost connection", () => {
  assert.match(retryingMessage(0), /^Connection lost, retrying\./);
  assert.match(retryingMessage(429), /^Too many requests, retrying\./);
  for (const status of [500, 502, 503]) assert.match(retryingMessage(status), /^The server has a problem, retrying\./);
});
