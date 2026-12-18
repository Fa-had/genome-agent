"use client";

import { useMemo, useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import {
  MAX_ALIGN_BP,
  align,
  differencesCsv,
  parseFasta,
  type Alignment,
  type FastaFile,
} from "@/lib/fasta";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const EXAMPLE_A = "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCT";
const EXAMPLE_B =
  EXAMPLE_A.slice(0, 26) + "G" + EXAMPLE_A.slice(27, 44) + EXAMPLE_A.slice(47);

function SequenceCard({
  title,
  file,
  error,
  onFile,
}: {
  title: string;
  file: FastaFile | null;
  error: string | null;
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
        onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
      />
      {error && (
        <Banner tone="error" className="mb-3">
          {error}
        </Banner>
      )}
      {file ? (
        <div
          className="rounded-lg border border-teal-200 bg-teal-50 px-4 py-3"
          data-testid="fasta-file"
        >
          <span className="font-mono text-[13px] font-medium">
            {file.fileName}
          </span>{" "}
          <span className="text-xs text-slate-600">
            {formatNumber(file.seq.length)} bp · {file.records} record
            {file.records === 1 ? "" : "s"}
          </span>
          {file.records > 1 && (
            <p className="m-0 mt-1 text-xs text-slate-700">
              Only the first record is compared.
            </p>
          )}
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

function AlignmentView({ al }: { al: Alignment }) {
  const blocks = [];
  for (let s = 0; s < al.columns; s += BLOCK) blocks.push(s);
  const cell = (a: string, b: string) =>
    a === "-" || b === "-" ? "bg-red-200" : a !== b ? "bg-amber-200" : "";
  return (
    <div
      className="overflow-x-auto"
      role="img"
      aria-label="Alignment of sequence A and sequence B"
    >
      {blocks.map((s) => {
        const cols = Array.from(
          { length: Math.min(BLOCK, al.columns - s) },
          (_, i) => s + i,
        );
        return (
          <div
            key={s}
            className="mb-4 grid grid-cols-[1.5rem_auto] font-mono text-[13px] leading-6"
          >
            <span className="text-slate-600">A</span>
            <span className="whitespace-pre">
              {cols.map((c) => (
                <span
                  key={c}
                  className={cn(
                    "inline-block w-[1.1ch] px-[0.35ch] box-content text-center",
                    cell(al.a[c], al.b[c]),
                  )}
                >
                  {al.a[c]}
                </span>
              ))}
            </span>
            <span />
            <span className="whitespace-pre text-slate-500">
              {cols.map((c) => (
                <span
                  key={c}
                  className="inline-block w-[1.1ch] px-[0.35ch] box-content text-center"
                >
                  {al.a[c] === al.b[c]
                    ? "|"
                    : al.a[c] === "-" || al.b[c] === "-"
                      ? " "
                      : "·"}
                </span>
              ))}
            </span>
            <span className="text-slate-600">B</span>
            <span className="whitespace-pre">
              {cols.map((c) => (
                <span
                  key={c}
                  className={cn(
                    "inline-block w-[1.1ch] px-[0.35ch] box-content text-center",
                    cell(al.a[c], al.b[c]),
                  )}
                >
                  {al.b[c]}
                </span>
              ))}
            </span>
          </div>
        );
      })}
    </div>
  );
}

export default function FastaComparePage() {
  const [a, setA] = useState<FastaFile | null>(null);
  const [b, setB] = useState<FastaFile | null>(null);
  const [errA, setErrA] = useState<string | null>(null);
  const [errB, setErrB] = useState<string | null>(null);
  const [result, setResult] = useState<Alignment | null>(null);

  async function load(
    file: File,
    set: (f: FastaFile | null) => void,
    setErr: (e: string | null) => void,
  ) {
    setResult(null);
    try {
      set(parseFasta(file.name, await file.text()));
      setErr(null);
    } catch (e) {
      set(null);
      setErr((e as Error).message);
    }
  }

  const tooLong =
    (a && a.seq.length > MAX_ALIGN_BP) || (b && b.seq.length > MAX_ALIGN_BP);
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
      <p className="mb-5 mt-2 text-[15px] text-slate-600">
        Align two DNA sequences and list every difference.
      </p>
      <Banner tone="info" className="mb-6">
        Preview: this runs in your browser with a simple aligner and compares up
        to {formatNumber(MAX_ALIGN_BP)} bp. The server comparison (Biopython, up
        to 50 MB per file) is not built yet, so results may differ on repeats
        and gaps.
      </Banner>

      <div className="grid gap-6 md:grid-cols-2">
        <SequenceCard
          title="Sequence A (reference)"
          file={a}
          error={errA}
          onFile={(f) => load(f, setA, setErrA)}
        />
        <SequenceCard
          title="Sequence B (query)"
          file={b}
          error={errB}
          onFile={(f) => load(f, setB, setErrB)}
        />
      </div>

      {tooLong && (
        <Banner tone="warning" className="mt-4">
          One sequence is longer than {formatNumber(MAX_ALIGN_BP)} bp. Use a
          shorter region until the server comparison exists.
        </Banner>
      )}

      <div className="mt-6 flex flex-wrap items-center gap-4">
        <Button
          disabled={!a || !b || !!tooLong}
          onClick={() => a && b && setResult(align(a.seq, b.seq))}
        >
          Compare sequences
        </Button>
        <button
          type="button"
          className="text-sm font-semibold text-teal-700 underline"
          onClick={() => {
            setA({
              fileName: "example_a.fa",
              records: 1,
              header: "example A",
              seq: EXAMPLE_A,
            });
            setB({
              fileName: "example_b.fa",
              records: 1,
              header: "example B",
              seq: EXAMPLE_B,
            });
            setErrA(null);
            setErrB(null);
            setResult(null);
          }}
        >
          Use example sequences
        </button>
        <span className="text-[13px] text-slate-600">
          Global alignment with affine gap scores.
        </span>
      </div>

      {result && (
        <div className="mt-8 flex flex-col gap-6" aria-live="polite">
          <div className="grid gap-5 md:grid-cols-3">
            {[
              {
                label: "Identity",
                value: `${(result.identity * 100).toFixed(1)}%`,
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
                    result.deletedBases
                      ? `${result.deletedBases} bp deleted in B`
                      : null,
                    result.insertedBases
                      ? `${result.insertedBases} bp inserted in B`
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
            <AlignmentView al={result} />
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
                {result.differences.map((d, i) => (
                  <tr
                    key={i}
                    className="border-b border-slate-200 last:border-0"
                  >
                    <td className="px-6 py-3.5 text-sm">{d.posA}</td>
                    <td className="px-4 py-3.5 text-sm">{d.type}</td>
                    <td className="px-4 py-3.5 font-mono text-sm">{d.inA}</td>
                    <td className="px-4 py-3.5 font-mono text-sm">{d.inB}</td>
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
          </Card>
        </div>
      )}
    </main>
  );
}
