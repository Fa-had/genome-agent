export function formatNumber(n: number | null | undefined): string {
  return n == null ? "—" : n.toLocaleString("en-US");
}

/** "1 variant", "1,234 variants" */
export function countVariants(n: number): string {
  return `${formatNumber(n)} variant${n === 1 ? "" : "s"}`;
}

/** The QC limits a job used: "PASS · QUAL ≥ 30 · DP ≥ 10". A limit of 0 means no check. */
export function qcLimits(qc: { pass_only: boolean; min_qual: number; min_dp: number }): string {
  const qual = qc.min_qual ? `QUAL ≥ ${qc.min_qual}` : "QUAL not checked";
  const dp = qc.min_dp ? `DP ≥ ${qc.min_dp}` : "DP not checked";
  return `${qc.pass_only ? "PASS · " : ""}${qual} · ${dp}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** "Today, 14:05" / "Yesterday, 09:12" / "12 Nov, 14:05" */
export function formatWhen(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86_400_000);
  if (diff === 0) return `Today, ${time}`;
  if (diff === 1) return `Yesterday, ${time}`;
  return `${d.getDate()} ${d.toLocaleString("en-GB", { month: "short" })}, ${time}`;
}

export function formatClock(iso: string): string {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** "3m 12s" between two ISO times. */
export function formatDuration(start: string | null | undefined, end: string | null | undefined): string | null {
  if (!start || !end) return null;
  const s = Math.max(0, Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000));
  return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
}

export function stripExtension(filename: string): string {
  return filename.replace(/\.(vcf|vcf\.gz|gz)$/i, "");
}
