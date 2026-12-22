import { toExchange, type Exchange } from "./chat-history.ts";
import { applyEvent, startAnswer, type ChatEvent, type LiveAnswer } from "./chat-stream.ts";

export const MAX_QUESTION = 500; // MAX_QUESTION in agents/chat_agent.py

/** Why this question cannot be sent, or null. */
export function checkQuestion(question: string): string | null {
  const length = [...question.trim()].length; // whole characters, as the API counts them
  if (!length) return "Type a question first.";
  return length > MAX_QUESTION ? `This question has ${length} characters. The limit is ${MAX_QUESTION}.` : null;
}

export type Outcome = {
  exchange: Exchange | null;
  problem: string | null;
  /** put the question back in the box, to try again */
  retry: boolean;
  next: "login" | "closed" | null;
};

/** Both limits have the code RATE_LIMITED; `reason` tells them apart, or the message if it is missing. */
function limitMessage(message: string, reason?: string | null): string {
  if (reason ? reason === "busy" : message.startsWith("Wait for the answer")) return "Please wait for the current answer to finish.";
  const most = /(\d+) questions per hour/.exec(message)?.[1];
  return most ? `You've reached the chat limit (${most} questions per hour). Try again later.` : message;
}

/** Asks one question and says what the page must do after it. It never throws. */
export async function runQuestion(
  id: string,
  question: string,
  ask: (question: string) => AsyncIterable<ChatEvent>,
  onChange: (live: LiveAnswer) => void,
  describe: (err: unknown) => string,
): Promise<Outcome> {
  let live = startAnswer(question);
  onChange(live);
  try {
    for await (const event of ask(question)) onChange((live = applyEvent(live, event)));
    const { reply, error, dropped } = live;
    if (!reply) throw new Error("The stream ended without a done event");
    // The error of a failed answer is already the message of the reply.
    const problem = error === reply.message ? null : error;
    return { exchange: toExchange(id, question, reply, dropped), problem, retry: error !== null, next: null };
  } catch (err) {
    const { status, message = "", reason } = err as { status?: number; message?: string; reason?: string | null };
    const { sentences } = live;
    const failed = {
      // Sentences that were already shown are verified, so they stay.
      exchange: sentences.length ? { id, question, sentences, message: "", notice: false, dropped: 0 } : null,
      retry: true,
    };
    if (status === 401) return { ...failed, problem: null, next: "login" };
    if (status === 404 && message.includes("not finished"))
      return { ...failed, problem: "Chat opens when the analysis is finished.", next: "closed" };
    return { ...failed, problem: status === 429 ? limitMessage(message, reason) : describe(err), next: null };
  }
}
