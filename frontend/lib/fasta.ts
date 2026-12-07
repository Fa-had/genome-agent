// FASTA parsing and a small global aligner. PREVIEW: it runs in the browser until the server
// endpoint (POST /api/tools/fasta-compare, FR-14, Biopython) exists. The two may differ on repeats and gaps.

export const MAX_ALIGN_BP = 2000; // keeps the browser fast and light: the matrices have n*m cells

export type FastaFile = { fileName: string; records: number; header: string; seq: string };

export function parseFasta(fileName: string, text: string): FastaFile {
  const lines = text.split(/\r?\n/);
  let records = 0;
  let header = "";
  let seq = "";
  for (const line of lines) {
    if (line.startsWith(">")) {
      records += 1;
      if (records === 1) header = line.slice(1).trim();
    } else if (records <= 1) {
      seq += line.replace(/\s+/g, "").toUpperCase();
    }
  }
  if (records === 0) throw new Error("This file has no FASTA header line (a line starting with >).");
  if (!/^[A-Z*-]+$/.test(seq)) throw new Error("The sequence has characters that are not letters.");
  return { fileName, records, header, seq: seq.replace(/\*/g, "") };
}

export type Difference = { posA: string; type: "Substitution" | "Deletion" | "Insertion"; inA: string; inB: string };
export type Alignment = {
  a: string;
  b: string;
  columns: number;
  matches: number;
  identity: number; // 0..1
  substitutions: number;
  indels: number; // events, not bases
  deletedBases: number; // bases in A missing in B
  insertedBases: number; // bases in B missing in A
  differences: Difference[];
};

const MATCH = 2;
const MISMATCH = -1;
const GAP_OPEN = -4; // first base of a gap
const GAP_EXTEND = -1; // each further base: one long gap beats several short ones
const NEG = -30000;
const clamp = (v: number) => (v < NEG ? NEG : v);

/** Global alignment with affine gaps (Gotoh): M ends in a base pair, X in a gap in B, Y in a gap in A. */
export function align(x: string, y: string): Alignment {
  const n = x.length;
  const m = y.length;
  const w = m + 1;
  const size = (n + 1) * w;
  const M = new Int16Array(size).fill(NEG);
  const X = new Int16Array(size).fill(NEG);
  const Y = new Int16Array(size).fill(NEG);
  // pointers: which state the previous cell was in (0 = M, 1 = X, 2 = Y)
  const pM = new Uint8Array(size);
  const pX = new Uint8Array(size);
  const pY = new Uint8Array(size);
  M[0] = 0;
  for (let i = 1; i <= n; i++) {
    X[i * w] = clamp(GAP_OPEN + (i - 1) * GAP_EXTEND);
    pX[i * w] = i === 1 ? 0 : 1;
  }
  for (let j = 1; j <= m; j++) {
    Y[j] = clamp(GAP_OPEN + (j - 1) * GAP_EXTEND);
    pY[j] = j === 1 ? 0 : 2;
  }
  for (let i = 1; i <= n; i++) {
    for (let j = 1; j <= m; j++) {
      const k = i * w + j;
      const d = k - w - 1;
      let best = M[d];
      let from = 0;
      if (X[d] > best) { best = X[d]; from = 1; }
      if (Y[d] > best) { best = Y[d]; from = 2; }
      M[k] = clamp(best + (x[i - 1] === y[j - 1] ? MATCH : MISMATCH));
      pM[k] = from;

      const u = k - w;
      let bx = M[u] + GAP_OPEN;
      let fx = 0;
      if (X[u] + GAP_EXTEND > bx) { bx = X[u] + GAP_EXTEND; fx = 1; }
      if (Y[u] + GAP_OPEN > bx) { bx = Y[u] + GAP_OPEN; fx = 2; }
      X[k] = clamp(bx);
      pX[k] = fx;

      const l = k - 1;
      let by = M[l] + GAP_OPEN;
      let fy = 0;
      if (Y[l] + GAP_EXTEND > by) { by = Y[l] + GAP_EXTEND; fy = 2; } // extend: previous cell is also in Y
      if (X[l] + GAP_OPEN > by) { by = X[l] + GAP_OPEN; fy = 1; }
      Y[k] = clamp(by);
      pY[k] = fy;
    }
  }
  let i = n;
  let j = m;
  const end = n * w + m;
  let state = M[end] >= X[end] && M[end] >= Y[end] ? 0 : X[end] >= Y[end] ? 1 : 2;
  const ra: string[] = [];
  const rb: string[] = [];
  while (i > 0 || j > 0) {
    const k = i * w + j;
    if (state === 0) {
      ra.push(x[i - 1]);
      rb.push(y[j - 1]);
      state = pM[k];
      i--;
      j--;
    } else if (state === 1) {
      ra.push(x[i - 1]);
      rb.push("-");
      state = pX[k];
      i--;
    } else {
      ra.push("-");
      rb.push(y[j - 1]);
      state = pY[k];
      j--;
    }
  }
  return summarise(ra.reverse().join(""), rb.reverse().join(""));
}

export function summarise(a: string, b: string): Alignment {
  let matches = 0;
  let substitutions = 0;
  let indels = 0;
  let deletedBases = 0;
  let insertedBases = 0;
  const differences: Difference[] = [];
  let posA = 0; // position in A (1-based) of the last base seen
  let col = 0;
  while (col < a.length) {
    const ca = a[col];
    const cb = b[col];
    if (ca !== "-" && cb !== "-") {
      posA++;
      if (ca === cb) matches++;
      else {
        substitutions++;
        differences.push({ posA: String(posA), type: "Substitution", inA: ca, inB: cb });
      }
      col++;
    } else if (cb === "-") {
      const start = posA + 1;
      let run = "";
      while (col < a.length && b[col] === "-" && a[col] !== "-") {
        run += a[col];
        posA++;
        col++;
      }
      indels++;
      deletedBases += run.length;
      differences.push({ posA: run.length > 1 ? `${start}–${posA}` : String(start), type: "Deletion", inA: run, inB: "—" });
    } else {
      let run = "";
      while (col < a.length && a[col] === "-" && b[col] !== "-") {
        run += b[col];
        col++;
      }
      indels++;
      insertedBases += run.length;
      differences.push({ posA: `after ${posA}`, type: "Insertion", inA: "—", inB: run });
    }
  }
  return { a, b, columns: a.length, matches, identity: a.length ? matches / a.length : 0, substitutions, indels, deletedBases, insertedBases, differences };
}

export function differencesCsv(diffs: Difference[]): string {
  const rows = [["position_in_A", "type", "in_A", "in_B"], ...diffs.map((d) => [d.posA, d.type, d.inA, d.inB])];
  return rows.map((r) => r.join(",")).join("\n") + "\n";
}
