import assert from "node:assert/strict";
import { test } from "node:test";

import { citedSources, toExchanges } from "./chat-history.ts";

const created_at = "2026-01-01T00:00:00Z";
const disclaimer = "Research use only" as const;
const user = (id: string, question: string) => ({ id, role: "user" as const, question, created_at });
const sentences = [
  { text: "First.", source_ids: ["PMID:1", "VCV:000000002"] },
  { text: "Second.", source_ids: ["PMID:1"] },
];
const history = [
  user("q1", "What is known?"),
  { id: "a1", role: "assistant" as const, reply: { kind: "answer" as const, message: "", sentences, disclaimer }, created_at },
  user("q2", "Am I ill?"),
  { id: "a2", role: "assistant" as const, reply: { kind: "declined" as const, message: "I cannot help.", disclaimer }, created_at },
];

test("each question is shown with its own reply, in order", () => {
  assert.deepEqual(toExchanges(history), [
    { id: "q1", question: "What is known?", notice: false, message: "", sentences, dropped: 0 },
    { id: "q2", question: "Am I ill?", notice: true, message: "I cannot help.", sentences: [], dropped: 0 },
  ]);
});

test("an empty history shows nothing, and a question without a reply is left out", () => {
  assert.deepEqual(toExchanges([]), []);
  assert.deepEqual(toExchanges([user("q0", "No reply"), ...history.slice(0, 2)]).map((e) => e.id), ["q1"]);
});

test("a source cited twice is listed once", () => {
  assert.deepEqual(citedSources(toExchanges(history)), ["PMID:1", "VCV:000000002"]);
});
