"use client";

import { ArrowRight, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { SourceChip } from "@/components/job/source-chip";
import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle, PreviewNote } from "@/components/ui/card";
import { Input } from "@/components/ui/field";
import { LogoMark } from "@/components/shell/logo";
import {
  INITIAL,
  SUGGESTIONS,
  answer,
  type ChatMessage,
} from "@/lib/mock/chat";
import { VARIANTS } from "@/lib/mock/results";
import { parseSource } from "@/lib/sources";

const LIMIT = 20;

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>(INITIAL);
  const [text, setText] = useState("");
  const [thinking, setThinking] = useState(false);
  const [asked, setAsked] = useState(2);
  const endRef = useRef<HTMLDivElement>(null);
  const limited = asked >= LIMIT;

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [messages, thinking]);

  function send(q: string) {
    const question = q.trim();
    if (!question || thinking || limited) return;
    setMessages((m) => [...m, { role: "user", text: question }]);
    setText("");
    setAsked((n) => n + 1);
    setThinking(true);
    setTimeout(() => {
      setMessages((m) => [...m, answer(question)]);
      setThinking(false);
    }, 700);
  }

  const cited = [
    ...new Set(
      messages.flatMap((m) =>
        "parts" in m ? m.parts.flatMap((p) => p.sources) : [],
      ),
    ),
  ];

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <Banner tone="info" className="mb-5">
        Preview: answers here are canned examples. The real chat (with the free
        language model and the Citation Verifier) is not connected yet.
      </Banner>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="flex min-h-140 flex-col overflow-hidden">
          <div
            className="flex flex-1 flex-col gap-5 overflow-y-auto p-6"
            role="log"
            aria-live="polite"
            aria-label="Conversation"
          >
            {messages.map((m, i) =>
              m.role === "user" ? (
                <div
                  key={i}
                  className="ml-auto max-w-[80%] rounded-2xl rounded-br-sm bg-teal-700 px-4 py-3 text-[15px] text-white"
                >
                  {m.text}
                </div>
              ) : (
                <div key={i} className="flex gap-3">
                  <span className="mt-1 flex size-7 flex-none items-center justify-center rounded-full bg-teal-50">
                    <LogoMark size={16} />
                  </span>
                  {"refusal" in m ? (
                    <div className="max-w-[80%] rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-[15px] leading-relaxed text-amber-900">
                      {m.refusal}
                    </div>
                  ) : (
                    <div className="min-w-0 max-w-[85%]">
                      {m.parts.map((p, j) => (
                        <p
                          key={j}
                          className="m-0 mb-2 text-[15px] leading-relaxed"
                        >
                          {p.text}{" "}
                          {p.sources.map((s) => (
                            <SourceChip key={s} id={s} />
                          ))}
                        </p>
                      ))}
                      {m.verified && (
                        <p className="m-0 flex items-center gap-1.5 text-xs font-semibold text-green-800">
                          <ShieldCheck className="size-3.5" aria-hidden />{" "}
                          {m.verified}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              ),
            )}
            {thinking && (
              <p className="m-0 text-sm text-slate-600" role="status">
                Reading this job&apos;s evidence…
              </p>
            )}
            <div ref={endRef} />
          </div>

          <div className="border-t border-slate-200 p-5">
            <div className="mb-3 flex flex-wrap gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  disabled={limited || thinking}
                  onClick={() => send(s)}
                  className="rounded-full border border-teal-200 bg-teal-50 px-3.5 py-2 text-[13px] font-medium text-teal-800 hover:bg-teal-100 disabled:opacity-50"
                >
                  {s}
                </button>
              ))}
            </div>
            {limited && (
              <Banner tone="warning" className="mb-3">
                <strong>You have asked {LIMIT} questions this hour.</strong> You
                can ask again later. Your earlier answers and the report are
                still here.
              </Banner>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                send(text);
              }}
              className="flex gap-3"
            >
              <div className="flex-1">
                <label
                  htmlFor="q"
                  className="mb-1.5 block text-[13px] font-semibold"
                >
                  Ask about this job&apos;s data
                </label>
                <Input
                  id="q"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder={
                    limited
                      ? "Questions resume later"
                      : "e.g. Which pathway is BRCA1 in?"
                  }
                  disabled={limited}
                />
              </div>
              <Button
                type="submit"
                disabled={!text.trim() || thinking || limited}
                className="mt-6"
              >
                Send <ArrowRight className="size-4" aria-hidden />
              </Button>
            </form>
            <p className="m-0 mt-2 text-xs text-slate-600">
              Answers use only this job&apos;s evidence. Up to {LIMIT} questions
              per hour.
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
              <li>Every sentence must cite one source ID.</li>
              <li>
                The Citation Verifier checks each ID and drops unsupported
                claims.
              </li>
            </ol>
          </Card>
          <Card className="p-5">
            <CardTitle className="mb-3 text-[15px]">
              Sources cited in this chat
            </CardTitle>
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-xs">
              {cited.map((s) => (
                <li key={s}>
                  <SourceChip id={s} />{" "}
                  <span className="ml-1 text-slate-600">
                    {parseSource(s).url ? "" : ""}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
          <Card className="p-5">
            <CardTitle className="mb-3 text-[15px]">Shortlist</CardTitle>
            <div className="flex flex-wrap gap-2">
              {VARIANTS.slice(0, 5).map((v) => (
                <span
                  key={v.id}
                  className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold"
                >
                  {v.gene}
                </span>
              ))}
              <span className="px-1 py-1 text-xs font-semibold text-teal-700">
                +15 more
              </span>
            </div>
          </Card>
          <PreviewNote />
        </div>
      </div>
    </main>
  );
}
