"use client";

import { AlertTriangle, RotateCw } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorPage } from "@/components/error-page";
import { CancelJobButton } from "@/components/job/cancel-job-button";
import { LogPanel } from "@/components/job/log-panel";
import { PipelineSteps } from "@/components/job/pipeline-steps";
import { Banner } from "@/components/ui/banner";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Button, LinkButton } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { api, unwrap } from "@/lib/api/client";
import { canRetry, CONNECTION_LOST, describeError } from "@/lib/api/errors";
import { useJobProgress } from "@/lib/api/hooks";
import { formatWhen } from "@/lib/format";
import { canCancel, CANCELLED } from "@/lib/job-cancel";
import { ordinal } from "@/lib/ordinal";
import { ANNOTATION_STEPS_DONE, PIPELINE } from "@/lib/pipeline";

// These failures come from the file or the settings, so retrying the same job fails the same way.
const NOT_RETRYABLE = /^(NO_VARIANTS_PASSED_QC|INVALID_VCF|UNSUPPORTED_BUILD)/;

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const [restartKey, setRestartKey] = useState(0);
  // a new key remounts the view, which reloads the job and restarts polling (used after a retry)
  return (
    <JobView
      key={`${id}-${restartKey}`}
      id={id}
      onRetried={() => setRestartKey((k) => k + 1)}
    />
  );
}

function JobView({ id, onRetried }: { id: string; onRetried: () => void }) {
  const router = useRouter();
  const toast = useToast();
  const { job, events, progress, error } = useJobProgress(id);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);

  const state = progress?.state ?? job?.state;
  useEffect(() => {
    if (state === "done") router.replace(`/jobs/${id}/summary`);
  }, [state, id, router]);

  if (error && (!job || !progress)) {
    return <ErrorPage status={error.status} onRetry={canRetry(error.status) ? onRetried : undefined} />;
  }
  if (!job || !progress) {
    return (
      <main className="mx-auto w-full max-w-295 px-8 py-10">
        <Spinner label="Loading the analysis" />
      </main>
    );
  }

  const stepsDone = progress.steps_done;
  const stepTitle = PIPELINE[Math.min(stepsDone, PIPELINE.length - 1)].title;
  const pct = Math.round((100 * stepsDone) / progress.steps_total);

  async function retry() {
    setRetrying(true);
    setRetryError(null);
    try {
      unwrap(
        await api.POST("/api/jobs/{job_id}/retry", {
          params: { path: { job_id: id } },
        }),
      );
      toast(`Job queued again. It resumes from ${stepTitle}.`);
      onRetried();
    } catch (e) {
      setRetryError(describeError(e));
    } finally {
      setRetrying(false);
    }
  }

  const retryable = !NOT_RETRYABLE.test(progress.error ?? "");
  const noneRanked = progress.error?.startsWith("NO_VARIANTS_PASSED_QC") ?? false;
  const meta = [
    job.filename,
    job.genome_build,
    job.started_at
      ? `started ${formatWhen(job.started_at)}`
      : `uploaded ${formatWhen(job.created_at)}`,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <main className="mx-auto w-full max-w-295 px-8 py-10">
      <Breadcrumb
        items={[{ label: "Dashboard", href: "/" }, { label: job.name }]}
      />
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
        <div>
          {state === "queued" && (
            <p className="m-0 text-xs font-semibold uppercase tracking-wide text-slate-600">
              Queued
            </p>
          )}
          <h1 className="m-0 text-[32px] font-bold tracking-tight">
            {state === "running" ? `Analysing ${job.name}` : job.name}
          </h1>
          <p className="mb-0 mt-1.5 font-mono text-[13px] text-slate-600">
            {meta}
          </p>
        </div>
        {/* onRetried reloads the job, so the page shows the new state at once. */}
        {canCancel(progress.state) && <CancelJobButton id={id} onCancelled={onRetried} />}
      </div>

      {error && (
        <Banner tone="warning" className="mt-6">
          {canRetry(error.status) ? CONNECTION_LOST : describeError(error)}
        </Banner>
      )}

      <div className="mt-6">
        {state === "failed" && (
          <div
            role="alert"
            className="flex flex-wrap items-start gap-4 rounded-xl border border-red-200 bg-red-50 p-6"
          >
            <AlertTriangle
              className="mt-1 size-6 flex-none text-red-700"
              aria-hidden
            />
            <div className="min-w-0 flex-1 basis-80">
              <h2 className="m-0 text-lg font-semibold text-red-800">
                {progress.error === CANCELLED ? "You cancelled the job" : "The job stopped"} at step {stepsDone + 1}, {stepTitle}
              </h2>
              <p className="mb-0 mt-1.5 text-[15px] text-slate-800">
                {progress.error ?? "An unexpected error stopped the job."}
              </p>
              {!retryable && !noneRanked && (
                <p className="mb-0 mt-2 text-sm text-slate-800">
                  Retrying would fail the same way. Start a new analysis with a
                  fixed file or different settings.
                </p>
              )}
              {noneRanked && (
                <div className="mt-2 text-sm text-slate-800">
                  <p className="m-0">
                    Only variants that pass QC can be shortlisted. This does not
                    mean the file has no important variants.
                  </p>
                  <p className="m-0 mt-1">
                    To try looser limits, start a new analysis with the same file
                    and open &quot;Advanced QC settings&quot;. Looser limits also
                    let in less reliable variants.
                  </p>
                </div>
              )}
              {retryable && stepsDone > 0 && (
                <p className="mb-0 mt-2 text-sm font-semibold text-green-800">
                  {stepsDone === 1
                    ? "Step 1 is saved."
                    : `Steps 1 to ${stepsDone} are saved.`}{" "}
                  Retrying resumes from {stepTitle}; nothing is re-uploaded.
                </p>
              )}
              {retryError && (
                <p className="mb-0 mt-2 text-sm text-red-900">{retryError}</p>
              )}
            </div>
            <div className="flex flex-wrap gap-3">
              {retryable ? (
                <Button onClick={retry} disabled={retrying}>
                  <RotateCw className="size-4" aria-hidden />{" "}
                  {retrying ? "Queuing…" : `Retry from ${stepTitle}`}
                </Button>
              ) : (
                <LinkButton href="/analyses/new">
                  Start a new analysis
                </LinkButton>
              )}
              <LinkButton href="/" variant="outline">
                Back to dashboard
              </LinkButton>
            </div>
          </div>
        )}

        {state === "running" && (
          <Card className="p-6">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="m-0 text-base font-semibold">
                Step {Math.min(stepsDone + 1, progress.steps_total)} of{" "}
                {progress.steps_total} · {stepTitle}
              </h2>
              {stepsDone >= ANNOTATION_STEPS_DONE && (
                <LinkButton href={`/jobs/${id}/variants`} size="sm" variant="outline">
                  View variants
                </LinkButton>
              )}
            </div>
            <div
              className="mt-3 h-2.5 overflow-hidden rounded-full bg-slate-200"
              role="progressbar"
              aria-valuenow={pct}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Analysis progress"
            >
              <div
                className="h-full rounded-full bg-teal-700 transition-[width] duration-500"
                style={{ width: `${Math.max(pct, 4)}%` }}
              />
            </div>
            <p className="mb-0 mt-3 text-[13px] text-slate-600">
              You can leave this page. Progress is saved and the job keeps
              running.
            </p>
          </Card>
        )}

        {state === "queued" && (
          <Card className="p-6">
            <h2 className="m-0 text-base font-semibold">Waiting in queue</h2>
            <p className="mb-0 mt-2 text-[15px] text-slate-700">
              {job.queue_position != null && (
                <>
                  <strong className="text-[22px] text-teal-700">
                    {ordinal(job.queue_position)}
                  </strong>{" "}
                  in line.{" "}
                </>
              )}
              You can leave this page; the job keeps its place.
            </p>
          </Card>
        )}
      </div>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[380px_minmax(0,1fr)]">
        <PipelineSteps
          state={progress.state}
          stepsDone={stepsDone}
          error={progress.error}
          events={events}
        />
        <LogPanel
          events={events}
          live={!error && (state === "running" || state === "queued")}
        />
      </div>
      <p className="mt-6 text-xs text-slate-600">
        Job ID <span className="font-mono">{job.id}</span> · include it if you
        report a problem
      </p>
    </main>
  );
}
