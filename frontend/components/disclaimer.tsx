// X-09: this text must be visible on every screen (it lives in the root layout).
export const DISCLAIMER =
  "Research use only. Not a diagnostic tool. Use public or anonymised data only.";

export function Disclaimer() {
  return (
    <p role="note" className="text-center text-xs text-muted-foreground">
      {DISCLAIMER}
    </p>
  );
}
