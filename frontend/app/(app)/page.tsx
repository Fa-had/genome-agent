"use client";

import { BookOpen, FlaskConical, ListFilter, Plus, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { DeleteJobButton } from "@/components/job/delete-job-button";
import { StatusPill } from "@/components/job/status-pill";
import { LogoMark } from "@/components/shell/logo";
import { Button, LinkButton } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/field";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { Banner } from "@/components/ui/banner";
import { api, unwrap, type Job } from "@/lib/api/client";
import { canRetry, describeError, retryingMessage } from "@/lib/api/errors";
import { useJobs, useUsageToday } from "@/lib/api/hooks";
import { formatNumber, formatWhen } from "@/lib/format";
import { withoutDeleted } from "@/lib/job-delete";
import { nearDailyLimit } from "@/lib/usage";

function useRunDemo() {
  const router = useRouter();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      const job = unwrap(await api.POST("/api/jobs/demo"));
      toast("Demo job queued.");
      router.push(`/jobs/${job.id}`);
    } catch (e) {
      setError(describeError(e));
      setBusy(false);
    }
  }
  return { run, busy, error };
}

function rowAction(job: Job) {
  if (job.state === "done")
    return { href: `/jobs/${job.id}/summary`, label: "Open results" };
  if (job.state === "failed")
    return { href: `/jobs/${job.id}`, label: "See what failed" };
  return { href: `/jobs/${job.id}`, label: "View progress" };
}

function AiLimitBanner({ className }: { className?: string }) {
  const { data } = useUsageToday();
  if (!data || !nearDailyLimit(data.providers)) return null;
  return (
    <Banner tone="warning" className={className}>
      Free AI limit almost used today. New jobs may wait or skip AI
      explanations.
    </Banner>
  );
}

export default function DashboardPage() {
  const { data, error, loading, reload } = useJobs();
  // Kept here instead of reloading: a poll that started before the delete could bring the row back.
  const [deletedIds, setDeletedIds] = useState<ReadonlySet<string>>(new Set());
  const jobs = useMemo(
    () => data && withoutDeleted(data, deletedIds),
    [data, deletedIds],
  );
  // Only while a job is active does useJobs try again by itself.
  const polling = error && canRetry(error.status) && data?.some((j) => j.state === "queued" || j.state === "running");
  const demo = useRunDemo();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (jobs ?? []).filter(
      (j) =>
        (status === "all" || j.state === status) &&
        (!q ||
          j.name.toLowerCase().includes(q) ||
          j.filename.toLowerCase().includes(q)),
    );
  }, [jobs, search, status]);

  if (loading && !jobs) {
    return (
      <main className="mx-auto w-full max-w-7xl px-8 py-10">
        <Spinner label="Loading your analyses" />
      </main>
    );
  }

  if (jobs && jobs.length === 0) return <EmptyDashboard demo={demo} />;

  return (
    <main className="mx-auto w-full max-w-7xl px-8 py-10">
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="m-0 text-[32px] font-bold tracking-tight">
            Your analyses
          </h1>
          <p className="mt-2 text-[15px] text-slate-600">
            Upload a VCF and get an evidence-linked research report. Every claim
            carries a source.
          </p>
        </div>
        <LinkButton href="/analyses/new">
          <Plus className="size-4" aria-hidden /> New analysis
        </LinkButton>
      </div>

      <AiLimitBanner className="mb-5" />
      {error && (
        <Banner tone={polling ? "warning" : "error"} className="mb-5">
          {polling ? retryingMessage(error.status) : describeError(error)}{" "}
          {!polling && <Button size="sm" variant="outline" onClick={() => void reload()}>Retry</Button>}
        </Banner>
      )}
      {demo.error && (
        <Banner tone="error" className="mb-5">
          {demo.error}
        </Banner>
      )}

      <div className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-teal-200 bg-teal-50 p-5">
        <div className="flex items-center gap-4">
          <span className="flex size-11 flex-none items-center justify-center rounded-lg bg-teal-100 text-teal-700">
            <FlaskConical className="size-5" aria-hidden />
          </span>
          <div>
            <p className="m-0 text-base font-semibold">
              New here? Try the demo VCF
            </p>
            <p className="m-0 mt-0.5 text-sm text-slate-700">
              ~100 public variants (GRCh38) with known ClinVar pathogenic
              variants mixed in. Usually takes a few minutes.
            </p>
          </div>
        </div>
        <Button variant="outline-teal" onClick={demo.run} disabled={demo.busy}>
          {demo.busy ? "Starting…" : "Run demo job"}
        </Button>
      </div>

      {jobs && <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-5">
          <CardTitle>Jobs</CardTitle>
          <div className="flex flex-wrap gap-3">
            <Input
              aria-label="Search jobs"
              placeholder="Search jobs"
              className="w-52"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select
              aria-label="Filter by status"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="w-40"
            >
              <option value="all">All statuses</option>
              <option value="done">Done</option>
              <option value="running">Running</option>
              <option value="queued">Queued</option>
              <option value="failed">Failed</option>
            </Select>
          </div>
        </div>
        {/* relative: keeps the hidden "Action" heading inside, or it makes a phone page wider */}
        <div className="relative overflow-x-auto">
          <table className="w-full min-w-215 border-collapse text-left">
            <thead>
              <tr className="border-y border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                <th className="px-6 py-3">Job</th>
                <th className="px-4 py-3">Build</th>
                <th className="px-4 py-3">Variants</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-6 py-3">
                  <span className="sr-only">Action</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((j) => {
                const action = rowAction(j);
                return (
                  <tr
                    key={j.id}
                    className="border-b border-slate-200 last:border-0"
                  >
                    <td className="px-6 py-4">
                      <Link
                        href={action.href}
                        className="text-sm font-semibold text-slate-900 no-underline hover:underline"
                      >
                        {j.name}
                      </Link>
                      <div className="mt-0.5 font-mono text-xs text-slate-600">
                        {j.filename}
                      </div>
                      {j.state === "failed" && j.error && (
                        <div className="mt-1 max-w-md text-xs text-red-800">
                          {j.error}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-4 text-sm text-slate-700">
                      {j.genome_build ?? "—"}
                    </td>
                    <td className="px-4 py-4 text-sm text-slate-700">
                      {formatNumber(
                        j.state === "done"
                          ? (j.n_passed_qc ?? j.n_variants)
                          : j.n_variants,
                      )}
                    </td>
                    <td className="px-4 py-4">
                      <StatusPill job={j} />
                    </td>
                    <td className="px-4 py-4 text-sm text-slate-700">
                      {formatWhen(j.created_at)}
                    </td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-2">
                        <LinkButton
                          href={action.href}
                          variant="outline"
                          size="sm"
                        >
                          {action.label}
                        </LinkButton>
                        <DeleteJobButton
                          job={j}
                          onDeleted={(id) =>
                            setDeletedIds((prev) => new Set(prev).add(id))
                          }
                        />
                      </div>
                    </td>
                  </tr>
                );
              })}
              {shown.length === 0 && (
                <tr>
                  <td
                    colSpan={6}
                    className="px-6 py-10 text-center text-sm text-slate-600"
                  >
                    No analyses match your search.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>}
    </main>
  );
}

function EmptyDashboard({ demo }: { demo: ReturnType<typeof useRunDemo> }) {
  const how = [
    {
      icon: ListFilter,
      title: "Filter and rank",
      text: "QC removes low-quality calls. A fixed scoring rule puts rare, damaging variants first.",
    },
    {
      icon: BookOpen,
      title: "Find the evidence",
      text: "ClinVar, gnomAD and ranked PubMed papers are gathered for each shortlisted variant.",
    },
    {
      icon: ShieldCheck,
      title: "Verify every claim",
      text: "The explanation cites a source on every line, and claims the source does not support are dropped.",
    },
  ];
  return (
    <main className="mx-auto w-full max-w-275 px-8 py-14">
      <Card className="px-6 py-12 text-center">
        <span className="mx-auto mb-5 flex size-16 items-center justify-center rounded-xl bg-teal-50">
          <LogoMark size={40} />
        </span>
        <h1 className="m-0 text-[32px] font-bold tracking-tight">
          No analyses yet
        </h1>
        <p className="mt-3 text-[15px] text-slate-600">
          Start with the demo VCF to see how a cited report looks, or upload
          your own file.
        </p>
        <AiLimitBanner className="mt-5 text-left" />
        {demo.error && (
          <Banner tone="error" className="mt-5 text-left">
            {demo.error}
          </Banner>
        )}
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Button onClick={demo.run} disabled={demo.busy}>
            {demo.busy ? "Starting…" : "Run demo job"}
          </Button>
          <LinkButton href="/analyses/new" variant="outline">
            Upload a VCF
          </LinkButton>
        </div>
        <p className="mt-3 text-[13px] text-slate-600">
          The demo uses ~100 public GRCh38 variants and usually takes a few minutes.
        </p>
      </Card>
      <h2 className="mb-4 mt-8 text-lg font-semibold">How it works</h2>
      <div className="grid gap-4 md:grid-cols-3">
        {how.map((h) => (
          <Card key={h.title} className="p-5">
            <h.icon className="mb-3 size-5 text-teal-700" aria-hidden />
            <h3 className="m-0 text-[15px] font-semibold">{h.title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-700">
              {h.text}
            </p>
          </Card>
        ))}
      </div>
      <Card className="mt-6 flex flex-wrap items-center justify-between gap-4 p-5">
        <div>
          <h3 className="m-0 text-[15px] font-semibold">
            Have two sequences instead?
          </h3>
          <p className="m-0 mt-1 text-sm text-slate-700">
            Compare two FASTA files and list every difference.
          </p>
        </div>
        <LinkButton href="/fasta" variant="outline-teal">
          Open FASTA compare
        </LinkButton>
      </Card>
    </main>
  );
}
