import * as React from "react";

import { cn } from "@/lib/utils";

const TONES = {
  green: "bg-green-100 text-green-800",
  sky: "bg-sky-100 text-sky-800",
  red: "bg-red-100 text-red-800",
  orange: "bg-orange-100 text-orange-800",
  amber: "bg-amber-100 text-amber-800",
  slate: "bg-slate-100 text-slate-700",
  teal: "bg-teal-50 text-teal-800 border border-teal-200",
} as const;

export type Tone = keyof typeof TONES;

export function Pill({
  tone = "slate",
  className,
  ...props
}: React.ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-block rounded-full px-2.5 py-1 text-xs font-semibold",
        TONES[tone],
        className,
      )}
      {...props}
    />
  );
}
