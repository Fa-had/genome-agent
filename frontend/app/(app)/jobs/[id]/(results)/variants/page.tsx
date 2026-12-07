"use client";

import { useParams, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { ClinvarPill } from "@/components/job/clinvar-pill";
import { SourceChip } from "@/components/job/source-chip";
import { Button, LinkButton } from "@/components/ui/button";
import { Banner } from "@/components/ui/banner";
import { Card, PreviewNote } from "@/components/ui/card";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { Pill } from "@/components/ui/pill";
import { VARIANTS, type Variant } from "@/lib/mock/results";
import { cn } from "@/lib/utils";
import { visibleVariant } from "@/lib/variant-selection";

function Drawer({ v, jobId }: { v: Variant; jobId: string }) {
  return (
    <aside
      aria-label={`Details for ${v.gene}`}
      className="overflow-hidden rounded-xl border border-slate-200 bg-white lg:sticky lg:top-4"
    >
      <div className="flex items-start justify-between gap-3 p-5">
        <div>
          <h2 className="m-0 text-[22px] font-bold">{v.gene}</h2>
          <p className="m-0 mt-1 font-mono text-xs text-slate-600">
            {v.position} · {v.rsid}
          </p>
        </div>
        <ClinvarPill value={v.clinvar} stars={v.stars} />
      </div>
      <div className="grid grid-cols-4 gap-2 px-5 pb-5">
        {[
          ["Effect", v.consequence],
          ["gnomAD AF", String(v.af ?? "—")],
          ["CADD", String(v.cadd)],
          ["SIFT / PolyPhen", v.sift],
        ].map(([k, val]) => (
          <div key={k} className="rounded-lg bg-slate-50 p-2.5">
            <p className="m-0 text-[10px] font-medium text-slate-600">{k}</p>
            <p className="m-0 mt-1 text-xs font-bold leading-tight">{val}</p>
          </div>
        ))}
      </div>

      <section className="border-t border-slate-200 p-5">
        <h3 className="m-0 mb-3 text-[15px] font-semibold">Why this score</h3>
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[13px]">
          {v.breakdown.map((b) => (
            <li key={b.label} className="flex justify-between">
              <span className="text-slate-700">{b.label}</span>
              <span className="font-mono font-semibold text-teal-700">
                +{b.points}
              </span>
            </li>
          ))}
          <li className="mt-1 flex justify-between border-t border-slate-200 pt-1.5 font-semibold">
            <span>Research priority score</span>
            <span className="font-mono">{v.score}</span>
          </li>
        </ul>
        {v.flags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {v.flags.map((f) => (
              <Pill key={f} tone="amber">
                {f}
              </Pill>
            ))}
          </div>
        )}
      </section>

      <section className="border-t border-slate-200 p-5">
        <h3 className="m-0 mb-3 text-[15px] font-semibold">Explanation</h3>
        {v.explanation.length === 0 && (
          <p className="m-0 text-[13px] text-slate-600">No explanation is available for this variant.</p>
        )}
        <div className="flex flex-col gap-2.5">
          {v.explanation.map((c, i) => (
            <p key={i} className="m-0 text-sm leading-relaxed">
              {c.text}{" "}
              {c.sources.map((s) => (
                <SourceChip key={s} id={s} />
              ))}
            </p>
          ))}
        </div>
      </section>

      <section className="border-t border-slate-200 p-5">
        <h3 className="m-0 mb-3 text-[15px] font-semibold">Papers</h3>
        {v.paperList.length === 0 && (
          <p className="m-0 text-[13px] text-slate-600">
            No papers found for this variant.
          </p>
        )}
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
          {v.paperList.map((p) => (
            <li key={p.source} className="flex gap-3 text-[13px]">
              <span className="w-9 flex-none font-mono font-bold text-teal-700">
                {p.score.toFixed(2)}
              </span>
              <span>
                <span className="block">{p.title}</span>
                <SourceChip id={p.source} />{" "}
                <span className="text-xs text-slate-600">{p.year}</span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <div className="border-t border-slate-200 p-5">
        <div className="mb-3 rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-center">
          <p className="m-0 text-xs font-semibold">IGV.js viewer</p>
          <p className="m-0 mt-1 font-mono text-[11px] text-slate-600">
            {v.region}
          </p>
        </div>
        <LinkButton
          href={`/jobs/${jobId}/chat`}
          variant="outline-teal"
          className="w-full"
        >
          Ask about this variant →
        </LinkButton>
      </div>
    </aside>
  );
}

export default function VariantsPage() {
  const { id } = useParams<{ id: string }>();
  const [gene, setGene] = useState("");
  const [consequence, setConsequence] = useState("all");
  const [maxAf, setMaxAf] = useState("0.01");
  const [clinvar, setClinvar] = useState("all");
  const [shortOnly, setShortOnly] = useState(true);
  const fromUrl = useSearchParams().get("variant");
  const [selected, setSelected] = useState<string | null>(null);

  const rows = useMemo(() => {
    const af = maxAf === "" ? Infinity : Number(maxAf);
    return VARIANTS.filter(
      (v) =>
        (!gene || v.gene.toLowerCase().includes(gene.toLowerCase())) &&
        (consequence === "all" || v.consequence === consequence) &&
        (v.af === null || v.af <= af) &&
        (clinvar === "all" || v.clinvar === clinvar) &&
        (!shortOnly || v.score >= 7),
    );
  }, [gene, consequence, maxAf, clinvar, shortOnly]);

  const current = visibleVariant(rows, selected ?? fromUrl);

  function resetFilters() {
    setGene("");
    setConsequence("all");
    setMaxAf("0.01");
    setClinvar("all");
    setShortOnly(true);
    setSelected(null);
  }

  return (
    <main className="mx-auto w-full max-w-352 px-8 py-8">
      <Banner tone="info" className="mb-5">
        Preview: this table uses sample data until the variants API is built.
      </Banner>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div>
          <Card className="mb-0 overflow-hidden">
            <div className="flex flex-wrap items-end gap-4 p-5">
              <Field label="Gene" htmlFor="gene" className="w-40">
                <Input
                  id="gene"
                  placeholder="e.g. BRCA1"
                  value={gene}
                  onChange={(e) => setGene(e.target.value)}
                />
              </Field>
              <Field label="Consequence" htmlFor="cons" className="w-40">
                <Select
                  id="cons"
                  value={consequence}
                  onChange={(e) => setConsequence(e.target.value)}
                >
                  <option value="all">All</option>
                  {[...new Set(VARIANTS.map((v) => v.consequence))].map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Max AF" htmlFor="af" className="w-28">
                <Input
                  id="af"
                  inputMode="decimal"
                  value={maxAf}
                  onChange={(e) => setMaxAf(e.target.value)}
                />
              </Field>
              <Field label="ClinVar" htmlFor="cv" className="w-44">
                <Select
                  id="cv"
                  value={clinvar}
                  onChange={(e) => setClinvar(e.target.value)}
                >
                  <option value="all">All</option>
                  {[
                    "Pathogenic",
                    "Likely pathogenic",
                    "Uncertain (VUS)",
                    "Not in ClinVar",
                  ].map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </Select>
              </Field>
              <Checkbox
                id="short"
                className="min-h-11 items-center"
                checked={shortOnly}
                onChange={(e) => setShortOnly(e.target.checked)}
                label="Shortlist only"
              />
              <span className="ml-auto text-[13px] text-slate-600" role="status">
                {rows.length} of {VARIANTS.length} sample variants
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-160 border-collapse text-left">
                <thead>
                  <tr className="border-y border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                    <th className="px-5 py-3">Score</th>
                    <th className="px-3 py-3">Variant</th>
                    <th className="px-3 py-3">Gene</th>
                    <th className="px-3 py-3">Consequence</th>
                    <th className="px-3 py-3">gnomAD AF</th>
                    <th className="px-3 py-3">ClinVar</th>
                    <th className="px-3 py-3">Papers</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((v) => (
                    <tr
                      key={v.id}
                      onClick={() => setSelected(v.id)}
                      className={cn(
                        "cursor-pointer border-b border-slate-200 last:border-0 hover:bg-slate-50",
                        v.id === current?.id &&
                          "bg-teal-50 shadow-[inset_3px_0_0_#0f766e] hover:bg-teal-50",
                      )}
                    >
                      <td className="px-5 py-3.5 text-sm font-bold text-teal-700">
                        {v.score}
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs">
                        <button
                          type="button"
                          className="text-left font-mono text-xs text-slate-900"
                          onClick={() => setSelected(v.id)}
                          aria-pressed={v.id === current?.id}
                        >
                          {v.position}
                        </button>
                      </td>
                      <td className="px-3 py-3.5 text-sm font-bold">
                        {v.gene}
                      </td>
                      <td className="px-3 py-3.5 text-sm text-slate-700">
                        {v.consequence}
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs">
                        {v.af ?? "—"}
                      </td>
                      <td className="px-3 py-3.5">
                        <ClinvarPill value={v.clinvar} stars={v.stars} />
                      </td>
                      <td className="px-3 py-3.5 text-sm text-slate-700">
                        {v.papers}
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td
                        colSpan={7}
                        className="px-5 py-10 text-center text-sm text-slate-600"
                      >
                        <p className="m-0 font-semibold text-slate-900">No variants match these filters</p>
                        <p className="mb-4 mt-2">Try a higher Max AF or switch off Shortlist only.</p>
                        <Button size="sm" variant="outline" onClick={resetFilters}>Reset filters</Button>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <div className="border-t border-slate-200 px-5 py-3">
              <PreviewNote />
            </div>
          </Card>
        </div>
        {current ? (
          <Drawer v={current} jobId={id} />
        ) : (
          <aside aria-label="Variant details">
            <Card className="p-5">
              <h2 className="m-0 text-[17px] font-semibold">Variant details</h2>
              <p className="mb-0 mt-2 text-sm text-slate-600">
                Change the filters to see variant details.
              </p>
            </Card>
          </aside>
        )}
      </div>
    </main>
  );
}
