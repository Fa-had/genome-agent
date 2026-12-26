export const CLINVAR_FILTERS = [
  "Pathogenic",
  "Likely_pathogenic",
  "Uncertain_significance",
  "Conflicting_classifications_of_pathogenicity",
  "Likely_benign",
  "Benign",
] as const;

export function annotationLabel(value: string): string {
  return value.replaceAll("_", " ").replaceAll("&", " · ");
}

export function clinvarLabel(value: string | null, accession: string | null): string {
  if (!value) return accession ? "Significance unavailable" : "No ClinVar record";
  return value.trim().toLowerCase() === "uncertain_significance"
    ? "Uncertain (VUS)"
    : annotationLabel(value);
}

export function consequenceTerms(values: string[]): string[] {
  return [...new Set(values.flatMap((value) => value.split("&")).filter((value) => value && value !== "unknown"))].sort();
}

/** One line of the score breakdown. A variant that is not in gnomAD gets rarity points, so say so. */
export function scoreLabel(factor: string, gnomadAf: number | null): string {
  return factor === "rarity" && gnomadAf === null ? "rarity (not in gnomAD)" : annotationLabel(factor);
}

/** Tells why the lower part of a long shortlist has no AI claims. */
export function explainNote(stats: { shortlisted: number; explain_top: number } | null | undefined): string | null {
  return stats && stats.shortlisted > stats.explain_top
    ? `AI explanations are for the top ${stats.explain_top} shortlisted variants.`
    : null;
}

/** Score flags come as a list of names, or as an object of name -> on/off. */
export function flagLabels(flags: unknown): string[] {
  if (!flags || typeof flags !== "object") return [];
  const names = Array.isArray(flags)
    ? flags.filter((flag) => typeof flag === "string")
    : Object.entries(flags).filter(([, on]) => on).map(([name]) => name);
  return names.map(annotationLabel);
}
