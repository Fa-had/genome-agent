// What IGV.js needs to draw one variant. IGV is given only these bases, so it never loads a genome.

export type ReferenceDna = {
  genome_build: string;
  chrom: string;
  start: number; // 1-based, both ends included
  end: number;
  chrom_length: number;
  dna: string;
};
export type Place = { pos: number; ref: string; alt: string };

export const MARK_COLOR = "rgb(126, 34, 206)"; // purple: IGV draws the bases in green, blue, orange and red
const CLOSE_UP = 10; // bases on each side when zoomed in: enough room for the letters

const short = (bases: string) => (bases.length > 6 ? `${bases.slice(0, 6)}…` : bases);

/** The last base the variant's REF covers. */
const refEnd = (v: Place) => v.pos + v.ref.length - 1;

const range = (chrom: string, start: number, end: number) => `chr${chrom}:${start}-${end}`;

/** The part to show: everything we have (±50 bp), or close up. */
export function locus(r: ReferenceDna, v: Place, closeUp: boolean): string {
  if (!closeUp) return range(r.chrom, r.start, r.end);
  return range(r.chrom, Math.max(r.start, v.pos - CLOSE_UP), Math.min(r.end, v.pos + CLOSE_UP));
}

export function igvConfig(r: ReferenceDna, v: Place) {
  const chr = `chr${r.chrom}`;
  // IGV reads the real position from the name, and the chromosome's length from @len.
  const fasta = `>${range(r.chrom, r.start, r.end)} @len=${r.chrom_length}\n${r.dna}\n`;
  // IGV counts from 0 and leaves the end out. A long REF is cut where our DNA ends.
  const mark = { chr, start: v.pos - 1, end: Math.min(refEnd(v), r.end) };
  return {
    loadDefaultGenomes: false, // else IGV downloads its genome list from igv.org
    reference: {
      id: "reference",
      name: r.genome_build,
      fastaURL: `data:text/plain;base64,${btoa(fasta)}`,
      wholeGenomeView: false,
    },
    locus: locus(r, v, false),
    minimumBases: 2 * CLOSE_UP + 1,
    tracks: [{
      type: "annotation" as const,
      name: "Variant",
      features: [{ ...mark, name: `${short(v.ref)}>${short(v.alt)}` }],
      color: MARK_COLOR,
      height: 45,
    }],
    roi: [{ name: "Variant", color: "rgba(126, 34, 206, 0.2)", features: [mark] }],
    // The drawer is narrow: leave out the toolbar and side columns.
    showNavigation: false,
    showIdeogram: false,
    showTrackLabels: false,
    showAxis: false,
    showGearColumn: false,
    showTrackDragHandles: false,
  };
}
