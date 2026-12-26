import assert from "node:assert/strict";
import { test } from "node:test";

import { checkQuestion, runQuestion } from "./chat-ask.ts";
import { readEvents, type ChatEvent, type LiveAnswer } from "./chat-stream.ts";

const disclaimer = "Research use only" as const;
const sentence = { text: "Verified.", source_ids: ["PMID:1"] };
const shown: ChatEvent = { type: "sentence", ...sentence };

/** Ask with a fake response: either an event stream, or an API error. */
async function ask(response: ChatEvent[] | { status: number; message: string; reason?: string }) {
  const seen: LiveAnswer[] = [];
  async function* fake() {
    if (!Array.isArray(response)) throw response;
    yield* readEvents(new Response(response.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("")).body!);
  }
  const outcome = await runQuestion("q1", "Why?", fake, (live) => seen.push(live), () => "described");
  return { ...outcome, seen };
}

test("429: the two limits get their own message and the question can be retried", async () => {
  const hour = await ask({ status: 429, message: "You can ask 20 questions per hour. Please try again later." });
  assert.equal(hour.problem, "You've reached the chat limit (20 questions per hour). Try again later.");
  const busy = await ask({ status: 429, message: "Wait for the answer to your last question first." });
  assert.equal(busy.problem, "Please wait for the current answer to finish.");
  for (const { exchange, retry, next } of [hour, busy]) assert.deepEqual([exchange, retry, next], [null, true, null]);
});

test("429: the reason field decides, whatever the message says", async () => {
  const busy = await ask({ status: 429, message: "New wording.", reason: "busy" });
  assert.equal(busy.problem, "Please wait for the current answer to finish.");
  const hour = await ask({ status: 429, message: "At most 5 questions per hour.", reason: "hourly_limit" });
  assert.equal(hour.problem, "You've reached the chat limit (5 questions per hour). Try again later.");
});

test("an error event shows its message once and keeps the verified sentences", async () => {
  const message = "The AI stopped before the answer was complete.";
  const reply = { kind: "answer" as const, intro: "", message, sentences: [sentence], disclaimer };
  const { exchange, problem, retry } = await ask([shown, { type: "error", reason: "ai_busy", message }, { type: "done", reply }]);
  assert.deepEqual([exchange?.sentences, exchange?.message, exchange?.notice], [[sentence], message, true]);
  assert.deepEqual([problem, retry], [null, true]);
});

test("a used up AI limit is shown once, as the reply, and the question can be retried", async () => {
  for (const reason of ["ai_daily_limit", "ai_busy", "job_budget", "failed"] as const) {
    const message = `Message for ${reason}`;
    const reply = { kind: "failed" as const, intro: "", message, disclaimer };
    const { exchange, problem, retry } = await ask([{ type: "error", reason, message }, { type: "done", reply }]);
    assert.deepEqual([exchange?.message, exchange?.notice, problem, retry], [message, true, null, true]);
  }
});

test("an answer that was given but not saved says so next to it", async () => {
  const reply = { kind: "answer" as const, intro: "", message: "", sentences: [sentence], disclaimer };
  const { exchange, problem } = await ask([shown, { type: "error", reason: "not_saved", message: "Not saved." }, { type: "done", reply }]);
  assert.deepEqual([exchange?.notice, problem], [false, "Not saved."]);
});

test("a lost connection keeps the verified sentences", async () => {
  const { exchange, problem, retry } = await ask([shown]);
  assert.deepEqual([exchange?.sentences, problem, retry], [[sentence], "described", true]);
});

test("no verified answer is a calm reply, with the number of dropped sentences", async () => {
  const message = "I could not find a verified answer in this job's data.";
  const reply = { kind: "no_data" as const, intro: "", message, disclaimer };
  const counts = { shown: 1, dropped: 2, ai_requests: 2 };
  const { exchange, problem, retry } = await ask([{ type: "done", reply, counts }]);
  assert.deepEqual(exchange, { id: "q1", question: "Why?", notice: false, message, sentences: [], dropped: 2 });
  assert.deepEqual([problem, retry], [null, false]);
});

test("401 goes to the login page, 404 closes the chat only if the job is not finished", async () => {
  assert.equal((await ask({ status: 401, message: "Log in" })).next, "login");
  const early = await ask({ status: 404, message: "The analysis of this job is not finished yet" });
  assert.deepEqual([early.problem, early.next], ["Chat opens when the analysis is finished.", "closed"]);
  const missing = await ask({ status: 404, message: "Job not found" });
  assert.deepEqual([missing.problem, missing.next], ["described", null]);
});

test("empty and too long questions are stopped before sending", () => {
  assert.equal(checkQuestion("  \n"), "Type a question first.");
  assert.equal(checkQuestion("a".repeat(501)), "This question has 501 characters. The limit is 500.");
  assert.equal(checkQuestion(` ${"😀".repeat(500)} `), null);
});
