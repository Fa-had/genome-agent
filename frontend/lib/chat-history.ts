import type { components } from "@/lib/api/types";

export type Exchange = {
  id: string;
  question: string;
  declined: boolean;
  message: string;
  sentences: { text: string; source_ids: string[] }[];
};

/** Joins each question with the reply that follows it. The API sends them in that order, oldest first. */
export function toExchanges(items: components["schemas"]["ChatMessage"][]): Exchange[] {
  return items.flatMap((item, i) => {
    const reply = items[i + 1]?.reply;
    if (item.role !== "user" || !item.question || !reply) return [];
    return {
      id: item.id,
      question: item.question,
      declined: reply.kind === "declined",
      message: reply.message,
      sentences: reply.sentences ?? [],
    };
  });
}

/** Every source ID once, in the order it was first cited. */
export function citedSources(exchanges: Exchange[]): string[] {
  return [...new Set(exchanges.flatMap((e) => e.sentences.flatMap((s) => s.source_ids)))];
}
