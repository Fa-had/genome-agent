import type { components } from "@/lib/api/types";

export type Exchange = {
  id: string;
  question: string;
  /** the message is a warning (declined, failed, cut short), not a normal reply */
  notice: boolean;
  message: string;
  sentences: { text: string; source_ids: string[] }[];
  /** sentences the verifier left out; the saved history does not have this number */
  dropped: number;
};

export function toExchange(
  id: string,
  question: string,
  reply: components["schemas"]["ChatReply"],
  dropped = 0,
): Exchange {
  return {
    id,
    question,
    notice: reply.message !== "" && reply.kind !== "count" && reply.kind !== "no_data",
    message: reply.message,
    // While the answer streams, the intro is its first sentence too.
    sentences: [...(reply.intro ? [{ text: reply.intro, source_ids: [] }] : []), ...(reply.sentences ?? [])],
    dropped,
  };
}

/** Joins each question with the reply that follows it. The API sends them in that order, oldest first. */
export function toExchanges(items: components["schemas"]["ChatMessage"][]): Exchange[] {
  return items.flatMap((item, i) => {
    const reply = items[i + 1]?.reply;
    if (item.role !== "user" || !item.question || !reply) return [];
    return toExchange(item.id, item.question, reply);
  });
}

/** Every source ID once, in the order it was first cited. */
export function citedSources(exchanges: Exchange[]): string[] {
  return [...new Set(exchanges.flatMap((e) => e.sentences.flatMap((s) => s.source_ids)))];
}
