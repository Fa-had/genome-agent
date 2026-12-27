/**
 * Turns the GET /api/jobs/{id}/stats answer into rows for the three Summary charts.
 * Every variant that passed QC is counted exactly once per chart, so each chart adds up to
 * `passed_qc`, the same total as the unfiltered variant table. Missing data is shown, not dropped.
 */

export type ChartRow = { label: string; n: number; highlight: boolean };
export type ChromRow = { c: string; n: number; s: boolean };

// Consequences that add points to the research priority score (SRS 4.4), highest points first.
const SCORED = [
  "stop_gained",
  "frameshift_variant",
  "splice_acceptor_variant",
  "splice_donor_variant",
  "start_lost",
  "missense_variant",
  "inframe_deletion",
  "inframe_insertion",
  "splice_region_variant",
];
const MAX_CONSEQUENCE_ROWS = 8;

const AF_BINS = [
  { key: "<0.1%", rare: true },
  { key: "0.1–<1%", rare: true },
  { key: "1–<5%", rare: false },
  { key: "≥5%", rare: false },
  { key: "unknown", rare: false },
];

const CHROMS = [...Array.from({ length: 22 }, (_, i) => String(i + 1)), "X", "Y"];
export const OTHER_CONTIGS = "Other";

/** One term for a joint value such as "missense_variant&splice_region_variant". */
function mainTerm(value: string): string {
  const terms = value.split("&").map((t) => t.replace(/^(conservative|disruptive)_(?=inframe_)/, ""));
  return SCORED.find((t) => terms.includes(t)) ?? terms[0];
}

function consequenceLabel(term: string): string {
  if (term === "unknown") return "not annotated";
  return term.replace(/_variant$/, "").replaceAll("_", " ");
}

/** All scored consequences found, then the most common others; the rest is summed as "other". */
export function consequenceRows(byConsequence: Record<string, number>): ChartRow[] {
  const counts = new Map<string, number>();
  for (const [value, n] of Object.entries(byConsequence)) {
    const term = mainTerm(value);
    counts.set(term, (counts.get(term) ?? 0) + n);
  }
  const rows = [...counts]
    .map(([term, n]) => ({ label: consequenceLabel(term), n, highlight: SCORED.includes(term) }))
    .sort((a, b) => b.n - a.n);
  if (rows.length <= MAX_CONSEQUENCE_ROWS) return rows;

  const scored = rows.filter((r) => r.highlight);
  const others = rows.filter((r) => !r.highlight);
  const keep = Math.max(MAX_CONSEQUENCE_ROWS - 1 - scored.length, 0);
  const shown = [...scored, ...others.slice(0, keep)].sort((a, b) => b.n - a.n);
  const rest = others.slice(keep).reduce((sum, r) => sum + r.n, 0);
  return rest > 0 ? [...shown, { label: "other", n: rest, highlight: false }] : shown;
}

/** gnomAD bins from rare to common, then variants without a frequency. */
export function afRows(byAf: Record<string, number>): ChartRow[] {
  return AF_BINS.map(({ key, rare }) => ({ label: key, n: byAf[key] ?? 0, highlight: rare }));
}

/** Chromosomes 1-22, X, Y (0 when absent); MT and unplaced contigs are summed as "Other". */
export function chromRows(
  byChromosome: Record<string, { count: number; shortlisted: number }>,
): ChromRow[] {
  const rows = CHROMS.map((c) => ({
    c,
    n: byChromosome[c]?.count ?? 0,
    s: (byChromosome[c]?.shortlisted ?? 0) > 0,
  }));
  const rest = Object.entries(byChromosome).filter(([c]) => !CHROMS.includes(c)).map(([, v]) => v);
  if (rest.length > 0) {
    rows.push({
      c: OTHER_CONTIGS,
      n: rest.reduce((sum, v) => sum + v.count, 0),
      s: rest.some((v) => v.shortlisted > 0),
    });
  }
  return rows;
}
