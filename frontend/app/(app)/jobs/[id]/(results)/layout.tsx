"use client";

import { Download } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorPage } from "@/components/error-page";
import { JobContext } from "@/components/job/job-context";
import { useDownload } from "@/components/job/use-download";
import { Banner } from "@/components/ui/banner";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { canRetry, describeError, retryingMessage } from "@/lib/api/errors";
import { countVariants, formatDuration } from "@/lib/format";
import { ANNOTATION_STEPS_DONE } from "@/lib/pipeline";
import { useQuery } from "@/lib/use-query";
import { cn } from "@/lib/utils";

const TABS = [
  { slug: "summary", label: "Summary" },
  { slug: "variants", label: "Variants" },
  { slug: "chat", label: "Chat" },
  { slug: "report", label: "Report" },
];

export default function ResultsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { id } = useParams<{ id: string }>();
  const pathname = usePathname();
  const router = useRouter();
  // The Report tab has its own download buttons.
  const reportTab = pathname === `/jobs/${id}/report`;
  const variantsTab = pathname === `/jobs/${id}/variants`;
  const { busy, error: downloadError, download } = useDownload(id);
  const [retrying, setRetrying] = useState(false);
  const { data: job, error, reload } = useQuery(
    async () =>
      unwrap(
        await api.GET("/api/jobs/{job_id}", {
          params: { path: { job_id: id } },
        }),
      ),
    [id, variantsTab],
    { pollWhile: ({ state }) => variantsTab && (state === "queued" || state === "running") },
  );

  const variantsReady = variantsTab && job?.state === "running" &&
    job.steps_done >= ANNOTATION_STEPS_DONE;
  const waitingForAnnotation = variantsTab && (job?.state === "queued" || job?.state === "running");
  useEffect(() => {
    if (job && job.state !== "done" && !waitingForAnnotation) router.replace(`/jobs/${id}`);
  }, [job, id, router, waitingForAnnotation]);

  async function retry() {
    setRetrying(true);
    try {
      await reload();
    } finally {
      setRetrying(false);
    }
  }

  // A failed refresh keeps the page, with its filters and selected variant.
  if (error && !retrying && (!job || !canRetry(error.status))) {
    return <ErrorPage status={error.status} onRetry={canRetry(error.status) ? retry : undefined} />;
  }
  const refreshFailed = error && (
    <Banner tone="warning" className="mt-4">
      {waitingForAnnotation ? retryingMessage(error.status) : describeError(error)}{" "}
      {!waitingForAnnotation && <Button size="sm" variant="outline" onClick={() => void reload()}>Retry</Button>}
    </Banner>
  );
  if (!job || (job.state !== "done" && !variantsReady) || retrying) {
    const summaryTab = pathname === `/jobs/${id}/summary`;
    return (
      <main className="mx-auto w-full max-w-336 px-8 py-10" aria-busy="true">
        <Spinner label={waitingForAnnotation ? "Waiting for annotation" : variantsTab ? "Loading variants" : "Loading results"} />
        {!retrying && refreshFailed}
        {(variantsTab || summaryTab) && (
          <div
            aria-hidden="true"
            className={cn(
              "mt-6 grid gap-6",
              variantsTab ? "lg:grid-cols-[minmax(0,1fr)_360px]" : "lg:grid-cols-3",
            )}
          >
            <div className="h-52 rounded-xl border border-slate-200 bg-slate-50" />
            <div className="h-52 rounded-xl border border-slate-200 bg-slate-50" />
            {summaryTab && (
              <div className="h-52 rounded-xl border border-slate-200 bg-slate-50" />
            )}
          </div>
        )}
      </main>
    );
  }

  const took = formatDuration(job.started_at, job.finished_at);
  const meta = [
    job.genome_build,
    job.filename,
    job.n_passed_qc != null
      ? `${countVariants(job.n_passed_qc)} passed QC`
      : null,
    job.state === "running" ? "Analysis in progress" : took ? `Done in ${took}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <JobContext.Provider value={job}>
      <div className="border-b border-slate-200 bg-white">
        <div className="mx-auto w-full max-w-336 px-8 pt-8">
          <Breadcrumb
            items={[{ label: "Dashboard", href: "/" }, { label: job.name }]}
          />
          <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="m-0 text-[32px] font-bold tracking-tight">
                {job.name}
              </h1>
              <p className="mb-0 mt-1.5 font-mono text-[13px] text-slate-600">
                {meta}
              </p>
            </div>
            {job.state !== "done" && <Link href={`/jobs/${id}`}>View progress</Link>}
            {job.state === "done" && !reportTab && (
              <Button disabled={busy !== null} onClick={() => download("pdf")}>
                <Download className="size-4" aria-hidden /> {busy === "pdf" ? "Preparing PDF…" : "Download PDF"}
              </Button>
            )}
          </div>
          {refreshFailed}
          {job.warning && <Banner tone="warning" className="mt-4">{job.warning}.</Banner>}
          {downloadError && !reportTab && <Banner tone="error" className="mt-4">{downloadError}</Banner>}
          <nav aria-label="Results" className="mt-5 flex gap-1">
            {TABS.filter((t) => job.state === "done" || t.slug === "variants").map((t) => {
              const href = `/jobs/${id}/${t.slug}`;
              const active = pathname === href;
              return (
                <Link
                  key={t.slug}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "-mb-px border-b-2 px-4 py-3 text-sm no-underline",
                    active
                      ? "border-teal-700 font-semibold text-teal-700"
                      : "border-transparent font-medium text-slate-700 hover:text-slate-900",
                  )}
                >
                  {t.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>
      {children}
    </JobContext.Provider>
  );
}
