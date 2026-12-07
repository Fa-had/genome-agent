import Link from "next/link";
import * as React from "react";

import { cn } from "@/lib/utils";

type Variant = "primary" | "outline" | "outline-teal" | "ghost" | "danger";
type Size = "md" | "sm";

export function buttonClass({
  variant = "primary",
  size = "md",
  className,
}: { variant?: Variant; size?: Size; className?: string } = {}) {
  return cn(
    "inline-flex items-center justify-center gap-2 rounded-lg font-semibold no-underline transition-colors disabled:opacity-50",
    size === "md"
      ? "min-h-11 px-[18px] text-sm"
      : "min-h-10 px-3.5 text-[13px]",
    variant === "primary" &&
      "bg-teal-700 text-white hover:bg-teal-800 hover:text-white",
    variant === "outline" &&
      "border border-slate-300 bg-white text-slate-900 hover:bg-slate-50 hover:text-slate-900",
    variant === "outline-teal" &&
      "border border-teal-700 bg-white text-teal-700 hover:bg-teal-50 hover:text-teal-800",
    variant === "ghost" &&
      "text-slate-700 hover:bg-slate-100 hover:text-slate-900",
    variant === "danger" &&
      "border border-red-300 bg-white text-red-800 hover:bg-red-50 hover:text-red-800",
    className,
  );
}

type ButtonProps = React.ComponentProps<"button"> & {
  variant?: Variant;
  size?: Size;
};

export function Button({
  variant,
  size,
  className,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={buttonClass({ variant, size, className })}
      {...props}
    />
  );
}

type LinkButtonProps = React.ComponentProps<typeof Link> & {
  variant?: Variant;
  size?: Size;
};

export function LinkButton({
  variant,
  size,
  className,
  ...props
}: LinkButtonProps) {
  return (
    <Link className={buttonClass({ variant, size, className })} {...props} />
  );
}
