import * as React from "react";

import { cn } from "@/lib/utils";

const CONTROL =
  "min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 text-[15px] text-slate-900 placeholder:text-slate-500 disabled:bg-slate-100";

export function Field({
  label,
  hint,
  htmlFor,
  children,
  className,
}: {
  label: string;
  hint?: string;
  htmlFor: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <label
        htmlFor={htmlFor}
        className="text-[13px] font-semibold text-slate-900"
      >
        {label}
      </label>
      {children}
      {hint && <p className="m-0 text-xs text-slate-600">{hint}</p>}
    </div>
  );
}

export const Input = React.forwardRef<
  HTMLInputElement,
  React.ComponentProps<"input">
>(function Input({ className, ...props }, ref) {
  return (
    <input
      ref={ref}
      className={cn(CONTROL, "aria-[invalid=true]:border-red-500", className)}
      {...props}
    />
  );
});

export function Select({
  className,
  ...props
}: React.ComponentProps<"select">) {
  return <select className={cn(CONTROL, "pr-8", className)} {...props} />;
}

export function Checkbox({
  id,
  label,
  className,
  ...props
}: Omit<React.ComponentProps<"input">, "type"> & { label: React.ReactNode }) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "flex cursor-pointer items-start gap-2.5 text-sm text-slate-700",
        className,
      )}
    >
      <input
        id={id}
        type="checkbox"
        className="mt-0.5 size-[18px] flex-none accent-teal-700"
        {...props}
      />
      <span>{label}</span>
    </label>
  );
}
