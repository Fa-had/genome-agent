import { Pill, type Tone } from "@/components/ui/pill";
import { clinvarLabel, reviewStars } from "@/lib/variant-display";

const TONES = new Map<string, Tone>([
  ["pathogenic", "red"],
  ["likely_pathogenic", "orange"],
  ["uncertain_significance", "amber"],
  ["uncertain_(vus)", "amber"],
  ["conflicting_classifications_of_pathogenicity", "amber"],
  ["likely_benign", "green"],
  ["benign", "green"],
]);

export function ClinvarPill({ value, accession = null, review }: {
  value: string | null;
  accession?: string | null;
  review?: string | null;
}) {
  const key = value?.trim().toLowerCase().replaceAll(" ", "_") ?? "";
  const tone = TONES.get(key) ?? "slate";
  const label = clinvarLabel(value, accession);
  const stars = key === "pathogenic" ? reviewStars(review) : 0;
  return (
    <span title={review?.replaceAll("_", " ")}>
      {/* A long label such as "Conflicting classifications of pathogenicity" may still wrap. */}
      <Pill tone={tone} className={label.length <= 20 ? "whitespace-nowrap" : undefined}>
        {label}
        {stars > 0 && <span role="img" aria-label={`${stars} of 4 review stars`}> {"★".repeat(stars)}</span>}
      </Pill>
    </span>
  );
}
