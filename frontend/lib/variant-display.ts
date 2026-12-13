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
