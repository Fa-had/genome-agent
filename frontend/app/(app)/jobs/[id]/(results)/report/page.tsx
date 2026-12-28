"use client";

import { Download } from "lucide-react";
import { useParams } from "next/navigation";
import { useEffect } from "react";

import { useJob } from "@/components/job/job-context";
import { useDownload } from "@/components/job/use-download";
import { Markdown } from "@/components/markdown";
import { useSession } from "@/components/shell/session";
import { Banner } from "@/components/ui/banner";
import { Button, LinkButton } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { describeError, toApiError } from "@/lib/api/errors";
import { formatNumber } from "@/lib/format";
import { useQuery } from "@/lib/use-query";

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const job = useJob();
  const {
    data: markdown,
    error,
    loading,
    reload,
  } = useQuery(async () => {
    const res = await fetch(`/api/jobs/${id}/report?format=md`, {
      credentials: "include",
    });
    if (!res.ok) throw toApiError(res.status, await res.json().catch(() => null));
    return res.text();
  }, [id]);
  const { busy, error: downloadError, download } = useDownload(id);
  // This request does not go through the API client, so a session that ended is noticed here.
  const { reload: checkLogin } = useSession();
  const loggedOut = error?.status === 401;
  useEffect(() => {
    if (loggedOut) void checkLogin();
  }, [loggedOut, checkLogin]);

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="p-5 wrap-anywhere sm:p-10">
          {loading && <Spinner label="Loading the report" />}
          {error && (
            <Banner tone="error">
              The report could not be loaded. {describeError(error)}{" "}
              <Button size="sm" variant="outline" onClick={() => void reload()}>Retry</Button>
            </Banner>
          )}
          {markdown && <Markdown>{markdown}</Markdown>}
          {markdown && (
            <p className="mb-0 mt-8 text-xs text-slate-600">
              The report above is generated from this job&apos;s results.
              Download it as PDF or Markdown.
            </p>
          )}
        </Card>
        <div className="flex flex-col gap-5">
          <Card className="p-5">
            <CardTitle className="mb-4 text-[15px]">Download</CardTitle>
            <div className="flex flex-col gap-2.5">
              <Button disabled={busy !== null} onClick={() => download("pdf")}>
                <Download className="size-4" aria-hidden />
                {busy === "pdf" ? "Preparing PDF…" : "PDF report"}
              </Button>
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() => download("md", `${job.name}.md`)}
              >
                <Download className="size-4" aria-hidden />
                {busy === "md" ? "Preparing Markdown…" : "Markdown report"}
              </Button>
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() => download("csv")}
              >
                <Download className="size-4" aria-hidden />
                {busy === "csv" ? "Preparing CSV…" : "Variant table (CSV)"}
              </Button>
              {downloadError && <Banner tone="error">{downloadError}</Banner>}
            </div>
          </Card>
          <Card className="p-5">
            <CardTitle className="mb-4 text-[15px]">Report details</CardTitle>
            <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-2.5 text-[13px]">
              <dt className="text-slate-600">Variants</dt>
              <dd className="m-0 font-semibold">
                {formatNumber(job.n_variants)}
              </dd>
              <dt className="text-slate-600">Passed QC</dt>
              <dd className="m-0 font-semibold">
                {formatNumber(job.n_passed_qc)}
              </dd>
              <dt className="text-slate-600">Genome build</dt>
              <dd className="m-0 font-semibold">{job.genome_build ?? "—"}</dd>
              <dt className="text-slate-600">Language model requests</dt>
              <dd className="m-0 font-semibold">
                {formatNumber(job.llm_requests)}
              </dd>
              <dt className="text-slate-600">Tokens (in / out)</dt>
              <dd className="m-0 font-semibold">
                {formatNumber(job.tokens_in)} / {formatNumber(job.tokens_out)}
              </dd>
            </dl>
          </Card>
          <LinkButton href={`/jobs/${id}/chat`} variant="outline-teal">
            Ask a question about this report →
          </LinkButton>
        </div>
      </div>
    </main>
  );
}
