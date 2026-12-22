"use client";

import { useParams } from "next/navigation";

import { Disclaimer } from "@/components/disclaimer";
import { SourceChip } from "@/components/job/source-chip";
import { LogoMark } from "@/components/shell/logo";
import { Banner } from "@/components/ui/banner";
import { Card, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { citedSources, toExchanges } from "@/lib/chat-history";
import { useQuery } from "@/lib/use-query";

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
  const exchanges = toExchanges(data?.items ?? []);
  const cited = citedSources(exchanges);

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
                        {s.source_ids.map((source) => (
                          <SourceChip key={source} id={source} />
                        ))}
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
          </div>
          <p className="m-0 border-t border-slate-200 p-5 text-xs text-slate-600">
            <Disclaimer />
          </p>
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
