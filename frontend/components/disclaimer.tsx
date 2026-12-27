import { DISCLAIMER, DISCLAIMER_SHORT } from "@/components/disclaimer-text";

export const DATA_SOURCES =
  "Data: MyVariant.info · ClinVar · PubMed · Europe PMC · UniProt";

/** X-09: must be visible on every screen. */
export function Disclaimer({ short = false, className }: { short?: boolean; className?: string }) {
  return <span className={className}>{short ? DISCLAIMER_SHORT : DISCLAIMER}</span>;
}
