"use client";

import { useParams } from "next/navigation";
import { useState } from "react";

import { Disclaimer } from "@/components/disclaimer";
import { SourceChip } from "@/components/job/source-chip";
import { LogoMark } from "@/components/shell/logo";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { api, askQuestion, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import {
  citedSources,
  toExchange,
  toExchanges,
  type Exchange,
} from "@/lib/chat-history";
import { applyEvent, startAnswer, type LiveAnswer } from "@/lib/chat-stream";
import { suggestQuestions } from "@/lib/chat-suggestions";
import { useQuery } from "@/lib/use-query";

const STATUS = {
  searching: "Searching this job's data…",
  writing: "Writing the answer…",
  correcting: "Correcting the answer…",
};

export default function ChatPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading } = useQuery(
    async () =>
      unwrap(
        await api.GET("/api/jobs/{job_id}/chat", {
          params: { path: { job_id: id } },
        }),
      ),
    [id],
  );
  // Only for the suggestions, so without it the chat still works.
  const { data: stats } = useQuery(
    async () =>
      unwrap(
        await api.GET("/api/jobs/{job_id}/stats", {
          params: { path: { job_id: id } },
        }),
      ),
    [id],
  );
  const [asked, setAsked] = useState<Exchange[]>([]);
  const [live, setLive] = useState<LiveAnswer | null>(null);
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [text, setText] = useState("");

  const exchanges = [...toExchanges(data?.items ?? []), ...asked];
  if (live) {
    const { question, sentences } = live;
    exchanges.push({ id: "live", question, sentences, declined: false, message: "" });
  }
  const cited = citedSources(exchanges);

  // Not cancelled when the user leaves the tab: the reply is then saved and in the history later.
  async function send(input: string) {
    const question = input.trim();
    if (!question || running || loading) return;
    let answer = startAnswer(question);
    setLive(answer);
    setRunning(true);
    setProblem(null);
    setText("");
    try {
      for await (const event of askQuestion(id, question)) {
        answer = applyEvent(answer, event);
        setLive(answer);
      }
      const { reply, error: failure } = answer;
      if (!reply) throw new Error("The stream ended without a done event");
      setAsked((a) => [...a, toExchange(`asked-${a.length}`, question, reply)]);
      setLive(null);
      // An error of the answer itself is already the message of the reply.
      if (failure !== reply.message) setProblem(failure);
    } catch (err) {
      setProblem(describeError(err));
      setText(question);
    } finally {
      setRunning(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="flex min-h-140 flex-col overflow-hidden">
          <div
            className="flex flex-1 flex-col gap-5 overflow-y-auto p-6"
            role="log"
            aria-label="Conversation"
          >
            {loading && <Spinner label="Loading the chat" />}
            {error && (
              <Banner tone="error">
                The chat could not be loaded. {describeError(error)}
              </Banner>
            )}
            {data && exchanges.length === 0 && (
              <p className="m-0 text-[15px] text-slate-600">
                No questions yet. Your questions about this job and their
                answers will appear here.
              </p>
            )}
            {exchanges.map((e) => (
              <div key={e.id} className="flex flex-col gap-5">
                <div className="ml-auto max-w-[80%] whitespace-pre-wrap wrap-anywhere rounded-2xl rounded-br-sm bg-teal-700 px-4 py-3 text-[15px] text-white">
                  {e.question}
                </div>
                <div className="flex gap-3">
                  <span className="mt-1 flex size-7 flex-none items-center justify-center rounded-full bg-teal-50">
                    <LogoMark size={16} />
                  </span>
                  <div className="min-w-0 max-w-[85%] text-[15px] leading-relaxed">
                    {e.sentences.map((s, i) => (
                      <p key={i} className="m-0 mb-2">
                        {s.text}{" "}
                        <span className="inline-flex flex-wrap gap-1">
                          {s.source_ids.map((source) => (
                            <SourceChip key={source} id={source} />
                          ))}
                        </span>
                      </p>
                    ))}
                    {e.message &&
                      (e.declined ? (
                        <Banner tone="warning">{e.message}</Banner>
                      ) : (
                        <p className="m-0">{e.message}</p>
                      ))}
                  </div>
                </div>
              </div>
            ))}
            {running && (
              <Spinner label={live?.status ? STATUS[live.status] : "Sending…"} />
            )}
            {problem && <Banner tone="error">{problem}</Banner>}
          </div>
          <div className="border-t border-slate-200 p-5">
            {stats && !running && !loading && (
              <div className="mb-4 flex flex-wrap gap-2">
                {suggestQuestions(stats.top_variants).map((question) => (
                  <button
                    key={question}
                    type="button"
                    onClick={() => send(question)}
                    className="rounded-full border border-teal-200 bg-teal-50 px-3.5 py-2 text-[13px] font-medium text-teal-800 hover:bg-teal-100"
                  >
                    {question}
                  </button>
                ))}
              </div>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                send(text);
              }}
              className="flex items-end gap-3"
            >
              <Field
                label="Ask about this job's data"
                htmlFor="question"
                className="flex-1"
              >
                <Input
                  id="question"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  maxLength={500}
                  autoComplete="off"
                />
              </Field>
              <Button type="submit" disabled={!text.trim() || running || loading}>
                Send
              </Button>
            </form>
            <p className="m-0 mt-3 text-xs text-slate-600">
              <Disclaimer />
            </p>
          </div>
        </Card>

        <div className="flex flex-col gap-5">
          <Card className="p-5">
            <CardTitle className="mb-3 text-[15px]">How answers work</CardTitle>
            <ol className="m-0 list-decimal pl-5 text-[13px] leading-relaxed text-slate-700">
              <li>
                The language model reads only this job&apos;s annotations,
                papers and gene info.
              </li>
              <li>Every sentence must cite at least one source ID.</li>
              <li>
                The Citation Verifier checks each ID and drops unsupported
                claims.
              </li>
            </ol>
          </Card>
          {cited.length > 0 && (
            <Card className="p-5">
              <CardTitle className="mb-3 text-[15px]">
                Sources cited in this chat
              </CardTitle>
              <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-xs">
                {cited.map((s) => (
                  <li key={s}>
                    <SourceChip id={s} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </main>
  );
}
