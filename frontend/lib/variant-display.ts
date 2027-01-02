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

/** ClinVar's review stars, 0 to 4. Same rule as REVIEW_STARS in bio/prioritiser.py. */
export function reviewStars(review: string | null | undefined): number {
  const status = (review ?? "").trim().toLowerCase().replaceAll(" ", "_");
  if (status === "practice_guideline") return 4;
  if (status === "reviewed_by_expert_panel") return 3;
  if (status.startsWith("criteria_provided,_multiple_submitters")) return 2;
  return status.startsWith("criteria_provided,") ? 1 : 0;
}

export function consequenceTerms(values: string[]): string[] {
  return [...new Set(values.flatMap((value) => value.split("&")).filter((value) => value && value !== "unknown"))].sort();
}

/** AI text can hold the special hyphens U+2010 and U+2011, which look squashed in the app's font. */
export function plainHyphens(text: string): string {
  return text.replace(/[\u2010\u2011]/g, "-");
}

/**
 * AI sentence for display: "criteria_provided,_single_submitter" -> "criteria provided, single submitter".
 * Only words made of letters change, so names like NM_000350.3 and c.12_14del stay as they are.
 */
export function claimText(sentence: string): string {
  return plainHyphens(sentence).replace(/\b[A-Za-z][a-z]+(?:,?_[a-z]+)+\b/g, (term) => term.replaceAll("_", " "));
}

/** A chat sentence. A list of papers starts with the title in quotes, and a title is shown as it was saved. */
export function chatText(sentence: string): string {
  const title = /^“[^”]*”/.exec(sentence)?.[0] ?? "";
  return title + claimText(sentence.slice(title.length));
}

/** One line of the score breakdown. A variant that is not in gnomAD gets rarity points, so say so. */
export function scoreLabel(factor: string, gnomadAf: number | null, flags: string[] = []): string {
  if (factor !== "rarity" || gnomadAf !== null) return annotationLabel(factor);
  return flags.includes("gnomad not checked") ? "rarity (gnomAD not checked)" : "rarity (not in gnomAD)";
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
