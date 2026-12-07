import { Pill, type Tone } from "@/components/ui/pill";
import type { ClinvarClass } from "@/lib/mock/results";

const TONE: Record<ClinvarClass, Tone> = {
  Pathogenic: "red",
  "Likely pathogenic": "amber",
  "Uncertain (VUS)": "amber",
  "Not in ClinVar": "slate",
  Benign: "green",
};

export function ClinvarPill({
  value,
  stars = 0,
}: {
  value: ClinvarClass;
  stars?: number;
}) {
  return (
    <Pill tone={TONE[value]}>
      {value}
      {value === "Pathogenic" && stars > 0 ? ` ${"★".repeat(stars)}` : ""}
    </Pill>
  );
}
