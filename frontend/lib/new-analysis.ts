// Rules of the New analysis form.
import { stripExtension } from "./format.ts";

/** The name for a new file. A name the user typed stays; one that came from the last file does not. */
export function nameForFile(current: string, fromLastFile: string, filename: string): string {
  return !current || current === fromLastFile ? stripExtension(filename) : current;
}

type Settings = { minQual: string; minDp: string; shortlist: string };

/** What is wrong with the QC settings, or null. Empty means the default. Same limits as the API. */
export function settingsProblem({ minQual, minDp, shortlist }: Settings): string | null {
  const bad = (text: string, min: number, max: number, whole: boolean) => {
    const value = Number(text);
    // Digits only: the API does not read "1e1" as a whole number.
    return text !== "" && !(value >= min && value <= max && (!whole || /^\d+$/.test(text)));
  };
  if (bad(minQual, 0, Number.MAX_VALUE, false)) return "Min QUAL must be 0 or more.";
  if (bad(minDp, 0, 2_147_483_647, true)) return "Min depth (DP) must be a whole number, 0 or more.";
  if (bad(shortlist, 1, 100, true)) return "Shortlist size must be a whole number from 1 to 100.";
  return null;
}
