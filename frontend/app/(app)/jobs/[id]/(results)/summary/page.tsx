"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { ClinvarPill } from "@/components/job/clinvar-pill";
import { useJob } from "@/components/job/job-context";
import { AF_BINS, CHROMS, CONSEQUENCE, VARIANTS } from "@/lib/mock/results";
import { BarList, ChromChart, Columns } from "@/components/charts/charts";
import { Banner } from "@/components/ui/banner";
import { Card, CardTitle, PreviewNote } from "@/components/ui/card";
import { Pill } from "@/components/ui/pill";
import { formatNumber } from "@/lib/format";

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

export default function SummaryPage() {
  const job = useJob();
  const { id } = useParams<{ id: string }>();
  const top = VARIANTS.slice(0, 5);

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <Banner tone="info" className="mb-6">
        Preview: the first two numbers come from your job. The charts,
        candidates and the other numbers are sample data until the variants API
        is built.
      </Banner>
      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Total variants"
          value={formatNumber(job.n_variants)}
          note={`in ${job.filename}`}
        />
        <Stat
          label="Passed QC"
          value={formatNumber(job.n_passed_qc)}
          note="PASS · QUAL ≥ 30 · DP ≥ 10"
        />
        <Stat
          label="Ti/Tv ratio"
          value="2.08"
          note="expected ~2.0–2.1 for WGS"
        />
        <Stat label="Shortlisted" value="20" note="rare + damaging, scored" />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Card className="p-6">
          <CardTitle className="mb-5">Consequence</CardTitle>
          <BarList
            rows={CONSEQUENCE.map((c) => ({
              label: c.label,
              n: c.n,
              highlight: c.scored,
            }))}
          />
          <p className="m-0 mt-4 text-xs text-slate-600">
            Teal marks consequences that count toward the priority score.
          </p>
        </Card>
        <Card className="p-6">
          <CardTitle className="mb-5">gnomAD allele frequency</CardTitle>
          <Columns
            rows={AF_BINS.map((b) => ({
              label: b.label,
              n: b.n,
              highlight: b.rare,
            }))}
          />
          <p className="m-0 mt-4 text-xs text-slate-600">
            Rare variants (teal, AF below 1%) are scored higher.
          </p>
        </Card>
        <Card className="p-6">
          <CardTitle className="mb-5">Variants per chromosome</CardTitle>
          <ChromChart rows={CHROMS} />
          <p className="m-0 mt-4 text-xs text-slate-600">
            Darker bars hold at least one shortlisted variant.
          </p>
        </Card>
      </div>

      <div className="mb-3 mt-8 flex items-baseline justify-between">
        <h2 className="m-0 text-xl font-semibold">Top candidates</h2>
        {top.length > 0 && (
          <Link
            href={`/jobs/${id}/variants`}
            className="text-sm font-semibold underline"
          >
            Browse sample variants →
          </Link>
        )}
      </div>
      {top.length === 0 && (
        <Card className="p-6">
          <p className="m-0 text-sm text-slate-600">No candidates are available in this preview.</p>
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
              <span className="text-lg font-bold">{v.gene}</span>
              <Pill tone="teal">Score {v.score}</Pill>
            </div>
            <p className="m-0 mt-2 font-mono text-xs text-slate-700">
              {v.position}
            </p>
            <p className="m-0 mt-1.5 text-[13px] text-slate-700">
              {v.consequence} · AF {v.af ?? "—"}
            </p>
            <div className="mt-3">
              <ClinvarPill value={v.clinvar} stars={v.stars} />
            </div>
          </Link>
        ))}
      </div>
      <div className="mt-4">
        <PreviewNote />
      </div>
    </main>
  );
}
