"use client";

import { useMemo, useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { compareFasta } from "@/lib/api/client";
import {
  MAX_BP,
  MAX_FASTA_BYTES,
  compareErrorMessage,
  differencesCsv,
  positionLabel,
  runs,
  type FastaResult,
} from "@/lib/fasta";
import { formatBytes, formatNumber } from "@/lib/format";

const EXAMPLE_A = "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCT";
const EXAMPLE_B =
  EXAMPLE_A.slice(0, 26) + "G" + EXAMPLE_A.slice(27, 44) + EXAMPLE_A.slice(47);
const MAX_ROWS = 500; // differences shown on the page; the CSV has all of them

function SequenceCard({
  title,
  file,
  disabled,
  onFile,
}: {
  title: string;
  file: File | null;
  disabled: boolean;
  onFile: (f: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <Card className="p-6">
      <div className="mb-4 flex items-center justify-between">
        <CardTitle>{title}</CardTitle>
        {file && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => input.current?.click()}
            className="text-[13px] font-semibold text-teal-700 hover:underline"
          >
            Replace
          </button>
        )}
      </div>
      <input
        ref={input}
        type="file"
        accept=".fa,.fasta,.fna,.txt"
        className="sr-only"
        aria-label={`Choose ${title}`}
        disabled={disabled}
        onChange={(e) => {
          const chosen = e.target.files?.[0];
          if (chosen) onFile(chosen);
          e.target.value = ""; // so the same file can be chosen again after a correction
        }}
      />
      {file ? (
        <div
          className="rounded-lg border border-teal-200 bg-teal-50 px-4 py-3"
          data-testid="fasta-file"
        >
          <span className="font-mono text-[13px] font-medium">{file.name}</span>{" "}
          <span className="text-xs text-slate-600">
            {formatBytes(file.size)}
          </span>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => input.current?.click()}
          className="w-full rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-6 text-sm font-semibold text-teal-700 hover:bg-teal-50"
        >
          Choose a FASTA file
        </button>
      )}
    </Card>
  );
}

const BLOCK = 60;
const COLOR = { match: "", substitution: "bg-amber-200", gap: "bg-red-200" };
const MARK = { match: "|", substitution: "·", gap: " " };

function AlignmentView({ a, b }: { a: string; b: string }) {
  const blocks = [];
  for (let s = 0; s < a.length; s += BLOCK)
    blocks.push(runs(a.slice(s, s + BLOCK), b.slice(s, s + BLOCK)));
  return (
    <div
      className="max-h-[32rem] overflow-auto"
      role="img"
      aria-label="Alignment of sequence A and sequence B"
    >
      {blocks.map((block, i) => (
        <div
          key={i}
          className="mb-4 grid grid-cols-[1.5rem_auto] font-mono text-[13px] leading-6"
        >
          <span className="text-slate-600">A</span>
          <span className="whitespace-pre tracking-[0.5ch]">
            {block.map((r, k) => (
              <span key={k} className={COLOR[r.kind]}>
                {r.a}
              </span>
            ))}
          </span>
          <span />
          <span className="whitespace-pre tracking-[0.5ch] text-slate-500">
            {block.map((r) => MARK[r.kind].repeat(r.a.length)).join("")}
          </span>
          <span className="text-slate-600">B</span>
          <span className="whitespace-pre tracking-[0.5ch]">
            {block.map((r, k) => (
              <span key={k} className={COLOR[r.kind]}>
                {r.b}
              </span>
            ))}
          </span>
        </div>
      ))}
    </div>
  );
}

export default function FastaComparePage() {
  const [a, setA] = useState<File | null>(null);
  const [b, setB] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<FastaResult | null>(null);

  function choose(set: (f: File) => void, file: File) {
    set(file);
    setResult(null);
    setError(null);
  }

  async function compare(fileA: File, fileB: File) {
    setResult(null);
    const big = [fileA, fileB].find((f) => f.size > MAX_FASTA_BYTES);
    if (big) {
      setError(
        `${big.name} is ${formatBytes(big.size)}. The limit is 1 MB per file and ${formatNumber(MAX_BP)} bp per sequence.`,
      );
      return;
    }
    setError(null);
    setBusy(true);
    try {
      setResult(await compareFasta(fileA, fileB));
    } catch (e) {
      setError(compareErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const csvUrl = useMemo(
    () =>
      result
        ? URL.createObjectURL(
            new Blob([differencesCsv(result.differences)], {
              type: "text/csv",
            }),
          )
        : null,
    [result],
  );

  return (
    <main className="mx-auto w-full max-w-295 px-8 py-10">
      <h1 className="m-0 text-[32px] font-bold tracking-tight">
        FASTA compare
      </h1>
      <p className="mb-6 mt-2 text-[15px] text-slate-600">
        Align two DNA sequences and list every difference. Up to{" "}
        {formatNumber(MAX_BP)} bp each. Your files are not saved.
      </p>

      <div className="grid gap-6 md:grid-cols-2">
        <SequenceCard
          title="Sequence A (reference)"
          file={a}
          disabled={busy}
          onFile={(f) => choose(setA, f)}
        />
        <SequenceCard
          title="Sequence B (query)"
          file={b}
          disabled={busy}
          onFile={(f) => choose(setB, f)}
        />
      </div>

      {error && (
        <Banner tone="error" className="mt-4">
          {error}
        </Banner>
      )}

      <div className="mt-6 flex flex-wrap items-center gap-4">
        <Button
          disabled={!a || !b || busy}
          onClick={() => a && b && compare(a, b)}
        >
          {busy ? "Comparing…" : "Compare sequences"}
        </Button>
        <button
          type="button"
          disabled={busy}
          className="text-sm font-semibold text-teal-700 underline"
          onClick={() => {
            choose(setA, new File([`>example A\n${EXAMPLE_A}\n`], "example_a.fa"));
            choose(setB, new File([`>example B\n${EXAMPLE_B}\n`], "example_b.fa"));
          }}
        >
          Use example sequences
        </button>
        <span className="text-[13px] text-slate-600">
          Global alignment with affine gap scores (Biopython).
        </span>
      </div>

      {result && (
        <div className="mt-8 flex flex-col gap-6" aria-live="polite">
          {result.warnings.map((w) => (
            <Banner key={w} tone="warning">
              {w}
            </Banner>
          ))}
          <div className="grid gap-5 md:grid-cols-3">
            {[
              {
                label: "Identity",
                value: `${result.identity_percent.toFixed(1)}%`,
                note: `${result.matches} of ${result.columns} aligned columns`,
              },
              {
                label: "Substitutions",
                value: String(result.substitutions),
                note: "single-base changes",
              },
              {
                label: "Indels",
                value: String(result.indels),
                note:
                  [
                    result.deleted_bases
                      ? `${result.deleted_bases} bp deleted in B`
                      : null,
                    result.inserted_bases
                      ? `${result.inserted_bases} bp inserted in B`
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ") || "none",
              },
            ].map((s) => (
              <Card key={s.label} className="p-5">
                <p className="m-0 text-[13px] font-medium text-slate-600">
                  {s.label}
                </p>
                <p
                  className="m-0 mt-1.5 text-[32px] font-bold leading-none tracking-tight"
                  data-testid={`stat-${s.label.toLowerCase()}`}
                >
                  {s.value}
                </p>
                <p className="m-0 mt-2 text-xs text-slate-600">{s.note}</p>
              </Card>
            ))}
          </div>

          <Card className="p-6">
            <div className="mb-4 flex items-center justify-between">
              <CardTitle>Alignment</CardTitle>
              <span className="flex gap-4 text-xs text-slate-700">
                <span className="flex items-center gap-1.5">
                  <span className="size-3 rounded-sm bg-amber-200" />{" "}
                  Substitution
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="size-3 rounded-sm bg-red-200" /> Gap
                </span>
              </span>
            </div>
            <AlignmentView a={result.aligned_a} b={result.aligned_b} />
          </Card>

          <Card className="overflow-hidden">
            <div className="flex items-center justify-between p-6">
              <CardTitle>Differences</CardTitle>
              {csvUrl && (
                <a
                  href={csvUrl}
                  download="fasta_differences.csv"
                  className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 px-3.5 text-[13px] font-semibold text-slate-900 no-underline hover:bg-slate-50 hover:text-slate-900"
                >
                  Download CSV
                </a>
              )}
            </div>
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-y border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-600">
                  <th className="px-6 py-3">Position (A)</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">In A</th>
                  <th className="px-4 py-3">In B</th>
                </tr>
              </thead>
              <tbody>
                {result.differences.slice(0, MAX_ROWS).map((d, i) => (
                  <tr
                    key={i}
                    className="border-b border-slate-200 last:border-0"
                  >
                    <td className="px-6 py-3.5 text-sm">{positionLabel(d)}</td>
                    <td className="px-4 py-3.5 text-sm capitalize">{d.type}</td>
                    <td className="px-4 py-3.5 break-all font-mono text-sm">{d.in_a || "—"}</td>
                    <td className="px-4 py-3.5 break-all font-mono text-sm">{d.in_b || "—"}</td>
                  </tr>
                ))}
                {result.differences.length === 0 && (
                  <tr>
                    <td
                      colSpan={4}
                      className="px-6 py-8 text-center text-sm text-slate-600"
                    >
                      The sequences are identical.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            {result.differences.length > MAX_ROWS && (
              <p className="m-0 border-t border-slate-200 px-6 py-3 text-sm text-slate-600">
                Showing the first {MAX_ROWS} of{" "}
                {formatNumber(result.differences.length)} differences. The CSV
                has all of them.
              </p>
            )}
          </Card>
        </div>
      )}
    </main>
  );
}
