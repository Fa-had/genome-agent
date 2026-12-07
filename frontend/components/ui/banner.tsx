import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

const STYLES = {
  warning: {
    box: "border-amber-300 bg-amber-50 text-amber-900",
    Icon: AlertTriangle,
  },
  info: { box: "border-teal-200 bg-teal-50 text-teal-900", Icon: Info },
  error: { box: "border-red-200 bg-red-50 text-red-900", Icon: XCircle },
  success: {
    box: "border-green-200 bg-green-50 text-green-900",
    Icon: CheckCircle2,
  },
} as const;

export function Banner({
  tone = "info",
  className,
  children,
  role,
}: {
  tone?: keyof typeof STYLES;
  className?: string;
  children: React.ReactNode;
  role?: string;
}) {
  const { box, Icon } = STYLES[tone];
  return (
    <div
      role={role ?? (tone === "error" ? "alert" : "status")}
      className={cn(
        "flex items-start gap-3 rounded-lg border px-4 py-3 text-sm",
        box,
        className,
      )}
    >
      <Icon className="mt-0.5 size-[18px] flex-none" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
