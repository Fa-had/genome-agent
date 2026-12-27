"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Disclaimer } from "@/components/disclaimer";
import { LogoMark } from "@/components/shell/logo";
import { useSession } from "@/components/shell/session";
import { cn } from "@/lib/utils";

const NAV = [
  {
    href: "/",
    label: "Dashboard",
    match: (p: string) => p === "/" || p.startsWith("/jobs"),
  },
  {
    href: "/analyses/new",
    label: "New analysis",
    match: (p: string) => p.startsWith("/analyses"),
  },
  {
    href: "/fasta",
    label: "FASTA compare",
    match: (p: string) => p.startsWith("/fasta"),
  },
];

export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useSession();
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (
        e instanceof KeyboardEvent
          ? e.key === "Escape"
          : !menuRef.current?.contains(e.target as Node)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const initial = (user?.email ?? "?").charAt(0).toUpperCase();

  return (
    <header className="flex flex-wrap items-center gap-6 border-b border-slate-200 bg-white px-8 py-2">
      <Link
        href="/"
        className="flex min-h-11 items-center gap-2.5 text-slate-900 no-underline hover:text-slate-900"
      >
        <LogoMark />
        <span className="text-[17px] font-bold">Genome Agent</span>
      </Link>
      <nav aria-label="Main" className="flex flex-wrap gap-1">
        {NAV.map((n) => {
          const active = n.match(pathname);
          return (
            <Link
              key={n.href}
              href={n.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "rounded-lg px-3.5 py-3 text-sm no-underline",
                active
                  ? "bg-teal-50 font-semibold text-teal-700"
                  : "font-medium text-slate-700 hover:bg-slate-50 hover:text-slate-900",
              )}
            >
              {n.label}
            </Link>
          );
        })}
      </nav>
      <div className="ml-auto flex items-center gap-3">
        <Disclaimer
          short
          className="rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-800"
        />
        <div className="relative" ref={menuRef}>
          <button
            type="button"
            aria-label="Account menu"
            aria-expanded={open}
            onClick={() => setOpen((o) => !o)}
            className="size-11 rounded-full border border-slate-300 bg-slate-100 text-[15px] font-semibold text-slate-700"
          >
            {initial}
          </button>
          {open && (
            <div
              role="menu"
              className="absolute right-0 z-20 mt-2 w-64 rounded-xl border border-slate-200 bg-white p-2 shadow-lg"
            >
              <p className="m-0 truncate px-3 py-2 text-[13px] text-slate-600">
                {user?.email}
              </p>
              <button
                type="button"
                role="menuitem"
                className="w-full rounded-lg px-3 py-2.5 text-left text-sm font-medium text-slate-900 hover:bg-slate-100"
                onClick={async () => {
                  await logout();
                  router.replace("/login");
                }}
              >
                Log out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
