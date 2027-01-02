// Helpers for the FASTA compare page. The comparison itself runs on the server (FR-14, Biopython).
import { ApiClientError, describeError } from "./api/errors.ts";
import type { components } from "./api/types.ts";

export type FastaResult = components["schemas"]["FastaCompareOut"];
export type Difference = FastaResult["differences"][number];

export const MAX_BP = 10_000; // same limits as bio/fasta.py; the server checks them again
export const MAX_FASTA_BYTES = 1024 * 1024;

export function positionLabel(d: Difference): string {
  if (d.type === "insertion") return d.start === 0 ? "before 1" : `after ${d.start}`;
  return d.start === d.end ? String(d.start) : `${d.start}–${d.end}`;
}

export function differencesCsv(differences: Difference[]): string {
  const rows = differences.map((d) => [positionLabel(d).replace("–", "-"), d.type, d.in_a, d.in_b]);
  return [["position_in_A", "type", "in_A", "in_B"], ...rows].map((r) => r.join(",") + "\n").join("");
}

export type Run = { kind: "match" | "substitution" | "gap"; a: string; b: string };

/** Neighbouring columns of the same kind together, so a long alignment needs few page elements. */
export function runs(a: string, b: string): Run[] {
  const out: Run[] = [];
  for (let i = 0; i < a.length; i++) {
    const kind = a[i] === "-" || b[i] === "-" ? "gap" : a[i] === b[i] ? "match" : "substitution";
    const last = out.at(-1);
    if (last?.kind === kind) {
      last.a += a[i];
      last.b += b[i];
    } else out.push({ kind, a: a[i], b: b[i] });
  }
  return out;
}

/** The API's own text for a problem with the file: describeError() speaks about VCF uploads. */
export function compareErrorMessage(err: unknown): string {
  if (err instanceof ApiClientError && ["INVALID_INPUT", "FILE_TOO_LARGE"].includes(err.code)) {
    return `${err.message}${err.line ? ` (line ${err.line} of the file)` : ""}.`;
  }
  return describeError(err);
}
