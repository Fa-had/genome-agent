import { parseSource } from "@/lib/sources";

/** A claim's source, as a small mono chip. Opens the real record. */
export function SourceChip({ id }: { id: string }) {
  const { label, url } = parseSource(id);
  const cls =
    "inline-block rounded border border-teal-200 bg-teal-50 px-1.5 py-0.5 font-mono text-[11px] text-teal-800 no-underline";
  return url ? (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className={`${cls} hover:bg-teal-100 hover:text-teal-800`}
    >
      {label}
    </a>
  ) : (
    <span className={cls}>{label}</span>
  );
}
