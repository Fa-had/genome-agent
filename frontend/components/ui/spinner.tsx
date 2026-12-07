export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <span
      role="status"
      className="inline-flex items-center gap-2 text-sm text-slate-600"
    >
      <span
        className="size-4 animate-spin rounded-full border-2 border-slate-300 border-t-teal-700"
        aria-hidden
      />
      {label}
    </span>
  );
}
