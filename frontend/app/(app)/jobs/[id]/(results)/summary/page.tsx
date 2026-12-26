"use client";

import Link from "next/link";

import { ClinvarPill } from "@/components/job/clinvar-pill";
import { useJob } from "@/components/job/job-context";
import { Disclaimer } from "@/components/disclaimer";
import { BarList, ChromChart, Columns } from "@/components/charts/charts";
import { Banner } from "@/components/ui/banner";
import { Button, LinkButton } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Pill } from "@/components/ui/pill";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { countVariants, formatNumber, qcLimits } from "@/lib/format";
import { afRows, chromRows, consequenceRows, OTHER_CONTIGS } from "@/lib/summary-stats";
import { useQuery } from "@/lib/use-query";
import { annotationLabel } from "@/lib/variant-display";

function Stat({
  label,
  value,
  note,
}: {
  label: string;
  value: string;
  note: string;
}) {
  return (
    <Card className="p-5">
      <p className="m-0 text-[13px] font-medium text-slate-600">{label}</p>
      <p className="m-0 mt-1.5 text-[32px] font-bold leading-none tracking-tight">
        {value}
      </p>
      <p className="m-0 mt-2 text-xs text-slate-600">{note}</p>
    </Card>
  );
}

function ChartNote({ total, children }: { total: number; children: React.ReactNode }) {
  return (
    <p className="m-0 mt-4 text-xs text-slate-600">
      Total: {countVariants(total)} that passed QC. {children}
    </p>
  );
}

export default function SummaryPage() {
  const job = useJob();
  const id = job.id;
  const { data: stats, error, reload } = useQuery(
    async () =>
      unwrap(
        await api.GET("/api/jobs/{job_id}/stats", {
          params: { path: { job_id: id } },
        }),
      ),
    [id],
  );

  if (!stats) {
    return (
      <main className="mx-auto w-full max-w-336 px-8 py-8" aria-busy={!error}>
        {error ? (
          <Banner tone="error">
            {describeError(error)}{" "}
            <Button size="sm" variant="outline" onClick={() => void reload()}>
              Retry
            </Button>
          </Banner>
        ) : (
          <Spinner label="Loading summary" />
        )}
      </main>
    );
  }

  const top = stats.top_variants;
  const chroms = chromRows(stats.by_chromosome);
  const otherContigs = chroms.find((r) => r.c === OTHER_CONTIGS)?.n ?? 0;

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Total variants"
          value={formatNumber(stats.total_variants)}
          note={`in ${job.filename}`}
        />
        <Stat
          label="Passed QC"
          value={formatNumber(stats.passed_qc)}
          note={qcLimits(stats.qc)}
        />
        <Stat
          label="Ti/Tv ratio"
          value={stats.ti_tv_ratio?.toFixed(2) ?? "—"}
          note="expected ~2.0–2.1 for WGS"
        />
        <Stat
          label="Shortlisted"
          value={formatNumber(stats.shortlisted)}
          note="by research priority score"
        />
      </div>

      {stats.passed_qc === 0 ? (
        <Card className="mt-5 p-6">
          <p className="m-0 text-sm font-semibold">No variants passed QC</p>
          <p className="m-0 mt-1 text-sm text-slate-600">
            There is nothing to chart for this job.
          </p>
        </Card>
      ) : (
        <div className="mt-5 grid gap-5 lg:grid-cols-3">
          <Card className="p-6">
            <CardTitle className="mb-5">Consequence</CardTitle>
            <BarList rows={consequenceRows(stats.by_consequence)} />
            <ChartNote total={stats.passed_qc}>
              Teal marks consequences that add to the research priority score.
            </ChartNote>
          </Card>
          <Card className="p-6">
            <CardTitle className="mb-5">gnomAD allele frequency</CardTitle>
            <Columns rows={afRows(stats.by_af)} />
            <ChartNote total={stats.passed_qc}>
              Teal marks rare variants (AF below 1%). Unknown means no gnomAD frequency was found.
            </ChartNote>
          </Card>
          <Card className="p-6">
            <CardTitle className="mb-5">Variants per chromosome</CardTitle>
            <ChromChart rows={chroms} />
            <ChartNote total={stats.passed_qc}>
              Darker bars hold at least one shortlisted variant.
              {otherContigs > 0 &&
                ` The last bar is MT and other contigs (${formatNumber(otherContigs)}).`}
            </ChartNote>
          </Card>
        </div>
      )}

      <div className="mb-3 mt-8 flex items-baseline justify-between">
        <h2 className="m-0 text-xl font-semibold">Top candidates</h2>
        {stats.passed_qc > 0 && (
          <Link
            href={`/jobs/${id}/variants`}
            className="text-sm font-semibold underline"
          >
            Browse all variants →
          </Link>
        )}
      </div>
      {top.length === 0 && (
        <Card className="p-6">
          <p className="m-0 text-sm font-semibold">No variants reached the shortlist</p>
          {/* Every variant that passes QC is ranked, so the shortlist is empty only when none passed. */}
          {stats.passed_qc === 0 && stats.total_variants > 0 && (
            <>
              <p className="m-0 mt-1 text-sm text-slate-600">
                Only variants that pass QC can be shortlisted, and none of the {countVariants(stats.total_variants)}{" "}
                in this file passed. This does not mean the file has no important variants.
              </p>
              <ul className="mb-0 mt-3 list-disc pl-5 text-sm text-slate-600">
                <li>The report shows how many variants failed each QC check.</li>
                <li>
                  To try looser limits, upload the file again and open &quot;Advanced QC settings&quot;. Looser
                  limits also let in less reliable variants.
                </li>
              </ul>
              <div className="mt-4 flex flex-wrap gap-3">
                <LinkButton href={`/jobs/${id}/report`} size="sm">See the QC summary</LinkButton>
                <LinkButton href="/analyses/new" size="sm" variant="outline">New analysis</LinkButton>
              </div>
            </>
          )}
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        {top.map((v) => (
          <Link
            key={v.id}
            href={`/jobs/${id}/variants?variant=${v.id}`}
            className="block rounded-xl border border-slate-200 bg-white p-4 text-slate-900 no-underline hover:border-teal-700 hover:text-slate-900"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-lg font-bold">{v.gene ?? "—"}</span>
              <Pill tone="teal">Score {v.priority_score ?? "—"}</Pill>
            </div>
            <p className="m-0 mt-2 break-all font-mono text-xs text-slate-700">
              {`chr${v.chrom}:${v.pos} ${v.ref}>${v.alt}`}
            </p>
            <p className="m-0 mt-1.5 text-[13px] text-slate-700">
              {v.consequence ? annotationLabel(v.consequence) : "—"} · AF {v.gnomad_af ?? "—"}
            </p>
            <div className="mt-3">
              <ClinvarPill value={v.clinvar_sig} accession={v.clinvar_id} review={v.clinvar_review} />
            </div>
          </Link>
        ))}
      </div>
      <p className="m-0 mt-4 text-xs text-slate-600">
        <Disclaimer /> Score is a research priority score.
      </p>
    </main>
  );
}
