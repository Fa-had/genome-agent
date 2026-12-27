import type { components } from "@/lib/api/types";

export type ChatEvent = components["schemas"]["ChatEvent"];

/** Reads server-sent events as they arrive. A chunk can end anywhere, even inside a letter. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      // Other lines are keep-alive comments or fields the chat does not use.
      const data = block.split(/\r?\n/).filter((line) => line.startsWith("data:"));
      if (data.length) yield JSON.parse(data.map((line) => line.slice(5)).join("\n"));
    }
  }
}

export type LiveAnswer = {
  question: string;
  status: ChatEvent["status"];
  sentences: { text: string; source_ids: string[] }[];
  error: string | null;
  reason: ChatEvent["reason"];
  reply: ChatEvent["reply"];
  dropped: number;
};

export const startAnswer = (question: string): LiveAnswer => ({
  question,
  status: null,
  sentences: [],
  error: null,
  reason: null,
  reply: null,
  dropped: 0,
});

/** The answer on screen after one more event. Its text comes from the events only. */
export function applyEvent(live: LiveAnswer, event: ChatEvent): LiveAnswer {
  switch (event.type) {
    case "status":
      return { ...live, status: event.status };
    case "sentence":
      return {
        ...live,
        sentences: [...live.sentences, { text: event.text ?? "", source_ids: event.source_ids ?? [] }],
      };
    case "error":
      return { ...live, error: event.message ?? null, reason: event.reason };
    case "done":
      return { ...live, status: null, reply: event.reply, dropped: event.counts?.dropped ?? 0 };
  }
}
