"use client";

import { Download } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";

import { useJob } from "@/components/job/job-context";
import { Markdown } from "@/components/markdown";
import { Banner } from "@/components/ui/banner";
import { buttonClass, Button, LinkButton } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { describeError } from "@/lib/api/errors";
import { formatNumber } from "@/lib/format";
import { fetchDownload, type DownloadKind } from "@/lib/report-download";
import { useQuery } from "@/lib/use-query";

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const job = useJob();
  const {
    data: markdown,
    error,
    loading,
  } = useQuery(async () => {
    const res = await fetch(`/api/jobs/${id}/report?format=md`, {
      credentials: "include",
    });
    if (!res.ok) throw new Error(String(res.status));
    return res.text();
  }, [id]);
  const [busy, setBusy] = useState<DownloadKind | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  // Not a plain link: a failed request would open the API's error instead of this page.
  async function download(kind: DownloadKind) {
    setBusy(kind);
    setDownloadError(null);
    try {
      const { blob, filename } = await fetchDownload(id, kind);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      // Give the browser time to start saving before the URL goes away.
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (err) {
      setDownloadError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="p-10">
          {loading && <Spinner label="Loading the report" />}
          {error && (
            <Banner tone="error">
              The report could not be loaded. {describeError(error)}
            </Banner>
          )}
          {markdown && <Markdown>{markdown}</Markdown>}
          {markdown && (
            <p className="mb-0 mt-8 text-xs text-slate-600">
              The report above is generated from this job&apos;s results.
              Download it as Markdown or PDF.
            </p>
          )}
        </Card>
        <div className="flex flex-col gap-5">
          <Card className="p-5">
            <CardTitle className="mb-4 text-[15px]">Download</CardTitle>
            <div className="flex flex-col gap-2.5">
              <a
                href={`/api/jobs/${id}/report?format=md`}
                download={`${job.name}.md`}
                className={buttonClass({ className: "w-full" })}
              >
                <Download className="size-4" aria-hidden /> Markdown report
              </a>
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={() => download("pdf")}
              >
                <Download className="size-4" aria-hidden />
                {busy === "pdf" ? "Preparing PDF…" : "PDF report"}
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
