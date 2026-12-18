import { Pill, type Tone } from "@/components/ui/pill";
import { clinvarLabel } from "@/lib/variant-display";

const TONES = new Map<string, Tone>([
  ["pathogenic", "red"],
  ["likely_pathogenic", "amber"],
  ["uncertain_significance", "amber"],
  ["uncertain_(vus)", "amber"],
  ["conflicting_classifications_of_pathogenicity", "amber"],
  ["likely_benign", "green"],
  ["benign", "green"],
]);

export function ClinvarPill({ value, accession = null, review, stars = 0 }: {
  value: string | null;
  accession?: string | null;
  review?: string | null;
  stars?: number;
}) {
  const key = value?.trim().toLowerCase().replaceAll(" ", "_") ?? "";
  const tone = TONES.get(key) ?? "slate";
  return (
    <span title={review?.replaceAll("_", " ")}>
      <Pill tone={tone}>
        {clinvarLabel(value, accession)}
        {key === "pathogenic" && stars > 0 ? ` ${"★".repeat(stars)}` : ""}
      </Pill>
    </span>
  );
}
