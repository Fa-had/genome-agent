import assert from "node:assert/strict";
import { test } from "node:test";

import { applyEvent, readEvents, startAnswer, type ChatEvent } from "./chat-stream.ts";

const sentence = { text: "Größe matters.", source_ids: ["PMID:1"] };
const reply = { kind: "answer" as const, intro: "", message: "", sentences: [sentence], disclaimer: "Research use only" as const };
const events: ChatEvent[] = [
  { type: "status", status: "searching" },
  { type: "status", status: "writing" },
  { type: "sentence", ...sentence },
  { type: "done", reply },
];

async function read(text: string, chunkSize: number) {
  const bytes = new TextEncoder().encode(text);
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += chunkSize) controller.enqueue(bytes.slice(i, i + chunkSize));
      controller.close();
    },
  });
  const found: ChatEvent[] = [];
  for await (const event of readEvents(body)) found.push(event);
  return found;
}

test("events are read however the stream is cut, and keep-alive comments are skipped", async () => {
  for (const newline of ["\n", "\r\n"]) {
    const text = events.map((e) => `: ping${newline}${newline}data: ${JSON.stringify(e)}${newline}${newline}`).join("");
    for (const size of [1, 7, text.length * 2]) assert.deepEqual(await read(text, size), events);
  }
});

test("an event that was cut off by a lost connection is not used", async () => {
  assert.deepEqual(await read('data: {"type":"status","status":"writing"}\n\ndata: {"type":"sent', 5), [events[1]]);
});

test("status, then sentences, then done", () => {
  const seen = [startAnswer("Why?")];
  for (const event of events) seen.push(applyEvent(seen[seen.length - 1], event));
  assert.deepEqual(seen.map((s) => s.status), [null, "searching", "writing", "writing", null]);
  assert.deepEqual(seen.map((s) => s.sentences.length), [0, 0, 0, 1, 1]);
  assert.deepEqual(seen.map((s) => Boolean(s.reply)), [false, false, false, false, true]);
  assert.deepEqual(seen[4], { question: "Why?", status: null, sentences: [sentence], error: null, reason: null, reply, dropped: 0 });
});

test("an error keeps the verified sentences that came before it", () => {
  const live = [events[2], { type: "error" as const, message: "Stopped." }].reduce(applyEvent, startAnswer("Why?"));
  assert.equal(live.error, "Stopped.");
  assert.deepEqual(live.sentences, [sentence]);
});
