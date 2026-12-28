"use client";

import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Disclaimer } from "@/components/disclaimer";
import { SourceChip } from "@/components/job/source-chip";
import { LogoMark } from "@/components/shell/logo";
import { useSession } from "@/components/shell/session";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { api, askQuestion, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { checkQuestion, runQuestion } from "@/lib/chat-ask";
import { citedSources, toExchanges, type Exchange } from "@/lib/chat-history";
import type { LiveAnswer } from "@/lib/chat-stream";
import { sourceKind } from "@/lib/sources";
import { suggestQuestions } from "@/lib/chat-suggestions";
import { useQuery } from "@/lib/use-query";
import { chatText } from "@/lib/variant-display";

const STATUS = {
  searching: "Searching this job's data…",
  writing: "Writing the answer…",
  correcting: "Correcting the answer…",
};

export default function ChatPage() {
  const { id } = useParams<{ id: string }>();
  const [asked, setAsked] = useState<Exchange[]>([]);
  const { data, error, loading, reload } = useQuery(async () => {
    const history = unwrap(
      await api.GET("/api/jobs/{job_id}/chat", {
        params: { path: { job_id: id } },
      }),
    );
    // Next keeps this page's state while another tab is open and loads again on return. The
    // history then has the answers of this visit too, so they would be shown twice.
    setAsked([]);
    return history;
  }, [id]);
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
  const [live, setLive] = useState<LiveAnswer | null>(null);
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [closed, setClosed] = useState(false);
  const [text, setText] = useState("");
  const box = useRef<HTMLInputElement>(null);

  // Checks the login again; without one, AuthGuard opens the login page.
  const { reload: checkLogin } = useSession();
  const loggedOut = error?.status === 401;
  useEffect(() => {
    if (loggedOut) checkLogin();
  }, [loggedOut, checkLogin]);

  const exchanges = [...toExchanges(data?.items ?? []), ...asked];
  if (live) {
    const { question, sentences } = live;
    exchanges.push({ id: "live", question, sentences, notice: false, message: "", dropped: 0 });
  }
  const cited = citedSources(exchanges);

  // Not cancelled when the user leaves the tab: the reply is then saved and in the history later.
  async function send(input: string, typed = false) {
    const question = input.trim();
    if (running || loading || closed) return;
    const reason = checkQuestion(question);
    setInvalid(reason);
    if (reason) return;
    setRunning(true);
    setProblem(null);
    if (typed) setText(""); // a suggestion must not delete what the user was typing
    box.current?.focus(); // the clicked button goes away or is disabled, which would lose the focus
    const { exchange, problem, retry, next } = await runQuestion(
      `asked-${asked.length}`,
      question,
      (q) => askQuestion(id, q),
      setLive,
      describeError,
    );
    if (exchange) setAsked((a) => [...a, exchange]);
    setLive(null);
    setProblem(problem);
    // Unless the next question was already typed while waiting.
    if (retry) setText((current) => current || question);
    setClosed(next === "closed");
    setRunning(false);
    if (next === "login") checkLogin();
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
                The chat could not be loaded. {describeError(error)}{" "}
                <Button size="sm" variant="outline" onClick={() => void reload()}>Retry</Button>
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
                        {chatText(s.text)}{" "}
                        <span className="inline-flex flex-wrap gap-1">
                          {s.source_ids.map((source) => (
                            <SourceChip key={source} id={source} />
                          ))}
                        </span>
                      </p>
                    ))}
                    {e.message &&
                      (e.notice ? (
                        <Banner tone="warning">{e.message}</Banner>
                      ) : (
                        <p className="m-0">{e.message}</p>
                      ))}
                    {e.dropped > 0 && (
                      <p className="m-0 mt-2 text-xs text-slate-600">
                        {e.dropped === 1 ? "1 sentence" : `${e.dropped} sentences`}{" "}
                        could not be verified against this job&apos;s sources
                        and {e.dropped === 1 ? "was" : "were"} left out.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            ))}
            {running && (
              <Spinner label={live?.status ? STATUS[live.status] : "Sending…"} />
            )}
            {problem && (
              <Banner tone={closed ? "info" : "error"}>{problem}</Banner>
            )}
          </div>
          <div className="border-t border-slate-200 p-5">
            {stats && !running && !loading && !closed && (
              <div className="mb-4 flex flex-wrap gap-2">
                {suggestQuestions(stats.top_variants, stats.paper_genes).map((question) => (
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
                send(text, true);
              }}
              className="flex items-end gap-3"
            >
              <Field
                label="Ask about this job's data"
                htmlFor="question"
                className="flex-1"
              >
                <Input
                  ref={box}
                  id="question"
                  placeholder="e.g. How many variants are shortlisted?"
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    setInvalid(null);
                  }}
                  disabled={closed}
                  aria-invalid={invalid !== null}
                  aria-describedby="question-error"
                  autoComplete="off"
                />
              </Field>
              <Button type="submit" disabled={running || loading || closed}>
                Send
              </Button>
            </form>
            <p
              id="question-error"
              role="alert"
              className="m-0 mt-2 text-[13px] text-red-800 empty:hidden"
            >
              {invalid}
            </p>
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
              <li>
                Counts, lists of papers and findings that were verified during
                the analysis come straight from this job&apos;s data, without
                asking the language model again.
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
                  <li key={s} className="flex items-center justify-between gap-3">
                    <SourceChip id={s} />
                    <span className="text-slate-600">{sourceKind(s)}</span>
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
