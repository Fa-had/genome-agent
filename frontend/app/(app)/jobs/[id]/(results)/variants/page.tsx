"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Disclaimer } from "@/components/disclaimer";
import { ClinvarPill } from "@/components/job/clinvar-pill";
import { GenomeView } from "@/components/job/genome-view";
import { useJob } from "@/components/job/job-context";
import { SourceChip } from "@/components/job/source-chip";
import { Button, LinkButton } from "@/components/ui/button";
import { Banner } from "@/components/ui/banner";
import { Card } from "@/components/ui/card";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { Pill } from "@/components/ui/pill";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import type { components, paths } from "@/lib/api/types";
import { countVariants } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { annotationLabel, claimText, CLINVAR_FILTERS, clinvarLabel, consequenceTerms, explainNote, flagLabels, scoreLabel } from "@/lib/variant-display";
import { cn } from "@/lib/utils";
import { visibleVariant } from "@/lib/variant-selection";

type Variant = components["schemas"]["Variant"];
type VariantDetail = components["schemas"]["VariantDetail"];
type VariantPage = components["schemas"]["VariantPage"];
type VariantQuery = NonNullable<paths["/api/jobs/{job_id}/variants"]["get"]["parameters"]["query"]>;
const PAGE_SIZE = 25;
const DETAILS = "variant-details";
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

function position(v: Variant) {
  return `chr${v.chrom}:${v.pos} ${v.ref}>${v.alt}`;
}

/** On a small screen the details are below the whole table, so a tap must bring them into view. */
function showDetails() {
  if (!window.matchMedia("(max-width: 1023px)").matches) return;
  requestAnimationFrame(() => document.getElementById(DETAILS)?.scrollIntoView({ block: "start" }));
}

function VariantClinvar({ v }: { v: Variant }) {
  return <ClinvarPill value={v.clinvar_sig} accession={v.clinvar_id} review={v.clinvar_review} />;
}

function ClaimList({ claims }: { claims: VariantDetail["claims"] }) {
  if (claims.length === 0) {
    return <p className="m-0 text-[13px] text-slate-600">No verified claims for this variant.</p>;
  }
  return (
    <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
      {claims.map((claim) => (
        <li key={claim.id} className="text-sm leading-relaxed">
          {claimText(claim.sentence)}{" "}
          <span className="inline-flex flex-wrap gap-1 align-middle">
            {claim.source_ids.map((source) => <SourceChip key={source} id={source} />)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function PaperList({ papers }: { papers: VariantDetail["papers"] }) {
  if (papers.length === 0) {
    return <p className="m-0 text-[13px] text-slate-600">No papers found for this variant.</p>;
  }
  // The paper summary is not shown: unlike claims, it has not passed the citation verifier.
  return (
    <ul className="m-0 flex list-none flex-col gap-3 p-0">
      {papers.map((paper) => (
        <li key={paper.pmid}>
          <p className="m-0 text-sm font-medium leading-snug">{paper.title ?? "Untitled paper"}</p>
          <p className="m-0 mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
            {[paper.journal, paper.year].filter(Boolean).join(" · ")}
            <SourceChip id={`PMID:${paper.pmid}`} />
          </p>
        </li>
      ))}
    </ul>
  );
}

/**
 * Loads the full variant. `row` is the table row, if it is on this page: it fills the drawer at
 * once while papers and claims load. Mount with key={variantId} so state never leaks between variants.
 */
function Drawer({ variantId, row }: { variantId: string; row?: Variant }) {
  const job = useJob();
  // Papers and claims arrive in later pipeline steps, so load again when the job moves on.
  const { data: detail, error, reload } = useQuery(async () => unwrap(await api.GET("/api/jobs/{job_id}/variants/{variant_id}", {
    params: { path: { job_id: job.id, variant_id: variantId } },
  })), [job.id, job.step, job.state]);
  const v = detail ?? row;
  const status = detail ? null : error ? (
    <Banner tone="error">
      {describeError(error)} <Button size="sm" variant="outline" onClick={() => reload()}>Retry</Button>
    </Banner>
  ) : (
    <Spinner label="Loading variant details" />
  );
  if (!v) return <aside id={DETAILS} aria-label="Variant details"><Card className="p-5">{status}</Card></aside>;

  const flags = flagLabels(v.flags);
  const breakdown = Object.entries(v.score_breakdown ?? {}).filter(([, points]) => typeof points === "number");
  return (
    <aside
      id={DETAILS}
      aria-label={`Details for ${v.gene || position(v)}`}
      className="overflow-hidden rounded-xl border border-slate-200 bg-white lg:sticky lg:top-4"
    >
      <div className="flex items-start justify-between gap-3 p-5">
        <div>
          <h2 className="m-0 text-[22px] font-bold">{v.gene ?? "Variant details"}</h2>
          <p className="m-0 mt-1 font-mono text-xs text-slate-600">
            {position(v)}{v.hgvs && ` · ${v.hgvs}`}
          </p>
          {v.clinvar_id && <SourceChip id={v.clinvar_id} />}
          <p className="m-0 mt-2 text-xs font-semibold text-slate-600"><Disclaimer short /></p>
        </div>
        <VariantClinvar v={v} />
      </div>
      <div className="grid grid-cols-2 gap-2 px-5 pb-5">
        {[
          ["Effect", v.consequence ? annotationLabel(v.consequence) : "—"],
          ["gnomAD AF", String(v.gnomad_af ?? "—")],
          ["CADD", String(v.cadd ?? "—")],
          ["SIFT / PolyPhen", `${v.sift ?? "—"} / ${v.polyphen ?? "—"}`],
        ].map(([k, val]) => (
          <div key={k} className="rounded-lg bg-slate-50 p-2.5">
            <p className="m-0 text-[10px] font-medium text-slate-600">{k}</p>
            <p className="m-0 mt-1 wrap-anywhere text-xs font-bold leading-tight">{val}</p>
          </div>
        ))}
      </div>

      <section className="border-t border-slate-200 p-5">
        <h3 className="m-0 mb-3 text-[15px] font-semibold">Research priority score</h3>
        {breakdown.length === 0 && (
          <p className="m-0 mb-2 text-[13px] text-slate-600">No score breakdown is available yet.</p>
        )}
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[13px]">
          {breakdown.map(([label, points]) => (
            <li key={label} className="flex justify-between">
              <span className="text-slate-700">{scoreLabel(label, v.gnomad_af, flags)}</span>
              <span className="font-mono font-semibold text-teal-700">
                {String(points)}
              </span>
            </li>
          ))}
          <li className="mt-1 flex justify-between border-t border-slate-200 pt-1.5 font-semibold">
            <span>Score</span>
            <span className="font-mono">{v.priority_score ?? "Pending"}</span>
          </li>
        </ul>
        {flags.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {flags.map((f) => (
              <Pill key={f} tone="amber">
                {f}
              </Pill>
            ))}
          </div>
        )}
      </section>

      <GenomeView jobId={job.id} variantId={variantId} variant={v} />

      {detail ? (
        <>
          <section className="border-t border-slate-200 p-5">
            <h3 className="m-0 mb-3 text-[15px] font-semibold">Verified claims</h3>
            <ClaimList claims={detail.claims} />
          </section>
          <section className="border-t border-slate-200 p-5">
            <h3 className="m-0 mb-3 text-[15px] font-semibold">Papers</h3>
            <PaperList papers={detail.papers} />
          </section>
        </>
      ) : (
        <div className="border-t border-slate-200 p-5">{status}</div>
      )}

      {job.state === "done" && <div className="border-t border-slate-200 p-5">
        <LinkButton
          href={`/jobs/${job.id}/chat`}
          variant="outline-teal"
          className="w-full"
        >
          Ask about this variant →
        </LinkButton>
      </div>}
    </aside>
  );
}

export default function VariantsPage() {
  const job = useJob();
  const id = job.id;
  const [gene, setGene] = useState("");
  const [consequence, setConsequence] = useState("");
  const [maxAf, setMaxAf] = useState("");
  const [clinvar, setClinvar] = useState("");
  const [shortOnly, setShortOnly] = useState(false);
  const [sort, setSort] = useState<"rank" | "position" | "score" | "gene" | "af">("rank");
  const [page, setPage] = useState(1);
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<string | null>();
  const fromUrl = useSearchParams().get("variant");
  const linkedId = selected === undefined && fromUrl && UUID.test(fromUrl) ? fromUrl : undefined;
  const af = maxAf.trim() === "" ? undefined : Number(maxAf);
  const invalidAf = af !== undefined && (!Number.isFinite(af) || af < 0 || af > 1);
  const query = useMemo<VariantQuery>(() => ({
    gene: gene.trim() || undefined,
    consequence: consequence || undefined,
    max_af: af,
    clinvar_sig: clinvar || undefined,
    shortlisted: shortOnly,
    sort,
    order: sort === "score" ? "desc" : "asc",
    page,
    page_size: PAGE_SIZE,
  }), [af, clinvar, consequence, gene, page, shortOnly, sort]);
  const key = JSON.stringify([id, job.step, query, retry]);
  const [result, setResult] = useState<{ key: string; data?: VariantPage; error?: string }>();

  useEffect(() => {
    if (invalidAf) return;
    const request = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const data = unwrap(await api.GET("/api/jobs/{job_id}/variants", {
          params: { path: { job_id: id }, query },
          signal: request.signal,
        }));
        if (!request.signal.aborted) setResult({ key, data });
      } catch (error) {
        if (!request.signal.aborted) setResult({ key, error: describeError(error) });
      }
    }, 150);
    return () => {
      clearTimeout(timer);
      request.abort();
    };
  }, [id, invalidAf, key, query]);

  const { data: stats } = useQuery(async () => unwrap(await api.GET("/api/jobs/{job_id}/stats", {
    params: { path: { job_id: id } },
  })), [id]);
  const response = result?.key === key && !invalidAf ? result : undefined;
  const rows = response?.data?.items ?? [];
  // A variant from the URL may be on another page of the table; the drawer loads it by ID.
  const currentId = linkedId ?? visibleVariant(rows, selected ?? null)?.id;
  const total = response?.data?.total;
  const pageCount = Math.max(1, Math.ceil((total ?? result?.data?.total ?? 0) / PAGE_SIZE));
  const terms = consequenceTerms(Object.keys(stats?.by_consequence ?? {}));

  function changeFilter() {
    setPage(1);
    setSelected(null);
  }

  function resetFilters() {
    setGene("");
    setConsequence("");
    setMaxAf("");
    setClinvar("");
    setShortOnly(false);
    changeFilter();
  }

  return (
    <main className="mx-auto w-full max-w-336 px-8 py-8">
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div>
          <Card className="mb-0 overflow-hidden">
            <div className="flex flex-wrap items-end gap-3 p-5">
              <Field label="Gene" htmlFor="gene" className="w-28">
                <Input
                  id="gene"
                  placeholder="e.g. BRCA1"
                  maxLength={100}
                  value={gene}
                  onChange={(e) => { setGene(e.target.value); changeFilter(); }}
                />
              </Field>
              <Field label="Consequence" htmlFor="cons" className="w-32">
                <Select
                  id="cons"
                  value={consequence}
                  onChange={(e) => { setConsequence(e.target.value); changeFilter(); }}
                >
                  <option value="">All</option>
                  {terms.map((c) => (
                    <option key={c} value={c}>{annotationLabel(c)}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Max AF" htmlFor="af" className="w-20">
                <Input
                  id="af"
                  inputMode="decimal"
                  placeholder="Any"
                  aria-invalid={invalidAf}
                  aria-describedby={invalidAf ? "af-error" : undefined}
                  value={maxAf}
                  onChange={(e) => { setMaxAf(e.target.value); changeFilter(); }}
                />
              </Field>
              <Field label="ClinVar" htmlFor="cv" className="w-32">
                <Select
                  id="cv"
                  value={clinvar}
                  onChange={(e) => { setClinvar(e.target.value); changeFilter(); }}
                >
                  <option value="">All</option>
                  {CLINVAR_FILTERS.map((c) => (
                    <option key={c} value={c}>{clinvarLabel(c, null)}</option>
                  ))}
                </Select>
              </Field>
              <Checkbox
                id="short"
                className="min-h-11 items-center"
                checked={shortOnly}
                onChange={(e) => { setShortOnly(e.target.checked); changeFilter(); }}
                label="Shortlist only"
              />
              <Field label="Sort by" htmlFor="sort" className="w-32">
                <Select id="sort" value={sort} onChange={(e) => {
                  const value = e.target.value;
                  if (value === "rank" || value === "position" || value === "score" || value === "gene" || value === "af") {
                    setSort(value);
                    changeFilter();
                  }
                }}>
                  <option value="rank">Rank</option>
                  <option value="position">Position</option>
                  <option value="score">Research priority score</option>
                  <option value="gene">Gene</option>
                  <option value="af">gnomAD AF</option>
                </Select>
              </Field>
              <span className="ml-auto text-[13px] text-slate-600" role="status">
                {total !== undefined && countVariants(total)}
              </span>
            </div>
            {explainNote(stats) && <p className="m-0 px-5 pb-4 text-[13px] text-slate-600">{explainNote(stats)}</p>}
            {invalidAf && <p id="af-error" className="mx-5 text-sm text-red-700">Enter an allele frequency between 0 and 1.</p>}
            {response?.error && (
              <Banner tone="error" className="mx-5 mb-4">
                {response.error} <Button size="sm" variant="outline" onClick={() => setRetry(retry + 1)}>Retry</Button>
              </Banner>
            )}
            {!response && !invalidAf && <div className="px-5 pb-5"><Spinner label="Loading variants" /></div>}
            {response?.data && <div className="overflow-x-auto">
              <table className="w-full min-w-160 border-collapse text-left">
                <thead>
                  <tr className="border-y border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                    <th className="px-5 py-3">Research priority score</th>
                    <th className="px-3 py-3">Variant</th>
                    <th className="px-3 py-3">Gene</th>
                    <th className="px-3 py-3">Consequence</th>
                    <th className="px-3 py-3">gnomAD AF</th>
                    <th className="px-3 py-3">ClinVar</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((v) => (
                    <tr
                      key={v.id}
                      onClick={() => { setSelected(v.id); showDetails(); }}
                      className={cn(
                        "cursor-pointer border-b border-slate-200 last:border-0 hover:bg-slate-50",
                        v.id === currentId &&
                          "bg-teal-50 shadow-[inset_3px_0_0_#0f766e] hover:bg-teal-50",
                      )}
                    >
                      <td className="px-5 py-3.5 text-sm font-bold text-teal-700">
                        {v.priority_score ?? "—"}
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs">
                        <button
                          type="button"
                          className="text-left font-mono text-xs text-slate-900"
                          onClick={() => setSelected(v.id)}
                          aria-pressed={v.id === currentId}
                        >
                          {position(v)}
                        </button>
                      </td>
                      <td className="px-3 py-3.5 text-sm font-bold">
                        {v.gene ?? "—"}
                      </td>
                      <td className="px-3 py-3.5 text-sm text-slate-700">
                        {v.consequence ? annotationLabel(v.consequence) : "—"}
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs">
                        {v.gnomad_af ?? "—"}
                      </td>
                      <td className="px-3 py-3.5">
                        <VariantClinvar v={v} />
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && (
                    <tr>
                      <td
                        colSpan={6}
                        className="px-5 py-10 text-center text-sm text-slate-600"
                      >
                        <p className="m-0 font-semibold text-slate-900">No variants match these filters</p>
                        <p className="mb-4 mt-2">Adjust a filter or reset the filters to see more variants.</p>
                        <Button size="sm" variant="outline" onClick={resetFilters}>Reset filters</Button>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>}
            {pageCount > 1 && (
              <nav aria-label="Variants pagination" className="flex items-center justify-between gap-3 border-t border-slate-200 px-5 py-3">
                <Button size="sm" variant="outline" disabled={!response?.data || page <= 1} onClick={() => { setPage(page - 1); setSelected(null); }}>Previous</Button>
                <span className="text-sm text-slate-600">Page {page} of {pageCount}</span>
                <Button size="sm" variant="outline" disabled={!response?.data || page >= pageCount} onClick={() => { setPage(page + 1); setSelected(null); }}>Next</Button>
              </nav>
            )}
          </Card>
        </div>
        {currentId ? (
          <Drawer key={currentId} variantId={currentId} row={rows.find((v) => v.id === currentId)} />
        ) : (
          <aside aria-label="Variant details">
            <Card className="p-5">
              <h2 className="m-0 text-[17px] font-semibold">Variant details</h2>
              <p className="mb-0 mt-2 text-sm text-slate-600">
                {response?.data ? "Change the filters to see variant details." : "Variant details appear when variants load."}
              </p>
            </Card>
          </aside>
        )}
      </div>
    </main>
  );
}
