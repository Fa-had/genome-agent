import { cn } from "@/lib/utils";

function EmptyChart({ children }: { children: string }) {
  return (
    <p className="m-0 rounded-lg bg-slate-50 px-4 py-10 text-center text-sm text-slate-600">
      {children}
    </p>
  );
}

/** Horizontal bars with a label and a count (Consequence). */
export function BarList({
  rows,
}: {
  rows: { label: string; n: number; highlight: boolean }[];
}) {
  if (rows.every((row) => row.n === 0)) {
    return <EmptyChart>No consequence data available.</EmptyChart>;
  }
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
      {rows.map((r) => (
        <li
          key={r.label}
          className="grid grid-cols-[96px_1fr_44px] items-center gap-3 text-[13px]"
        >
          <span className="text-slate-700">{r.label}</span>
          <span className="h-3 rounded-full bg-slate-100" aria-hidden>
            <span
              className={cn(
                "block h-full rounded-full",
                r.highlight ? "bg-teal-700" : "bg-slate-400",
              )}
              style={{ width: `${r.n === 0 ? 0 : Math.max((r.n / max) * 100, 1.5)}%` }}
            />
          </span>
          <span className="text-right font-mono text-xs text-slate-700">
            {r.n.toLocaleString("en-US")}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Vertical columns with a count on top and a label below (gnomAD AF bins). */
export function Columns({
  rows,
  height = 170,
}: {
  rows: { label: string; n: number; highlight: boolean }[];
  height?: number;
}) {
  if (rows.every((row) => row.n === 0)) {
    return <EmptyChart>No allele frequency data available.</EmptyChart>;
  }
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div
      className="flex items-end gap-3"
      style={{ height: height + 40 }}
      role="img"
      aria-label={rows.map((r) => `${r.label}: ${r.n}`).join(", ")}
    >
      {rows.map((r) => (
        <div
          key={r.label}
          className="flex flex-1 flex-col items-center justify-end gap-1.5"
        >
          <span className="font-mono text-[11px] text-slate-700">
            {r.n.toLocaleString("en-US")}
          </span>
          <span
            className={cn(
              "w-full rounded-t",
              r.highlight ? "bg-teal-700" : "bg-slate-400",
            )}
            style={{ height: r.n === 0 ? 0 : Math.max((r.n / max) * height, 3) }}
          />
          <span className="text-[11px] text-slate-600">{r.label}</span>
        </div>
      ))}
    </div>
  );
}

/** One thin column per chromosome; dark when it holds a shortlisted variant. */
export function ChromChart({
  rows,
  height = 190,
}: {
  rows: { c: string; n: number; s: boolean }[];
  height?: number;
}) {
  if (rows.every((row) => row.n === 0)) {
    return <EmptyChart>No chromosome counts available.</EmptyChart>;
  }
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div role="img" aria-label="Variants per chromosome">
      <div className="flex items-end gap-1" style={{ height }}>
        {rows.map((r) => (
          <span
            key={r.c}
            className={cn(
              "flex-1 rounded-t-sm",
              r.s ? "bg-teal-700" : "bg-teal-200",
            )}
            style={{ height: (r.n / max) * height }}
            title={`chr${r.c}: ${r.n}`}
          />
        ))}
      </div>
      <div className="mt-1.5 flex gap-1">
        {rows.map((r) => (
          <span
            key={r.c}
            className="flex-1 text-center text-[10px] text-slate-600"
          >
            {[
              "1",
              "2",
              "3",
              "4",
              "5",
              "6",
              "7",
              "8",
              "9",
              "10",
              "11",
              "13",
              "15",
              "17",
              "19",
              "21",
              "X",
            ].includes(r.c)
              ? r.c
              : ""}
          </span>
        ))}
      </div>
    </div>
  );
}
