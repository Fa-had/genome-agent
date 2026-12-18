import * as React from "react";

import { cn } from "@/lib/utils";

export function Card({ className, ...props }: React.ComponentProps<"section">) {
  return (
    <section
      className={cn("rounded-xl border border-slate-200 bg-white", className)}
      {...props}
    />
  );
}

export function CardTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return (
    <h2 className={cn("m-0 text-[17px] font-semibold", className)} {...props} />
  );
}

/** Small grey note under a mock-data block, as in the design. */
export function PreviewNote({ children }: { children?: React.ReactNode }) {
  return (
    <p className="m-0 text-xs text-slate-600">
      {children ??
        "Preview data: this part of the API is not built yet. Names and numbers are illustrative."}
    </p>
  );
}
