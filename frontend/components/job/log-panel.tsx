"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import type { JobEvent } from "@/lib/api/client";
import { formatClock } from "@/lib/format";
import { cn } from "@/lib/utils";

export function LogPanel({
  events,
  live,
  className,
}: {
  events: JobEvent[];
  live: boolean;
  className?: string;
}) {
  const endRef = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [events.length]);

  const asText = events
    .map((e) => `${formatClock(e.created_at)} ${e.step ?? "job"} ${e.message}`)
    .join("\n");

  return (
    <section
      aria-label="Live log"
      className={cn("rounded-xl bg-slate-900 p-6 text-slate-100", className)}
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="m-0 text-base font-semibold text-white">
          {live ? "Live log" : "Log"}
        </h2>
        {live ? (
          <span className="flex items-center gap-1.5 text-xs text-teal-300">
            <span
              className="size-1.5 animate-pulse rounded-full bg-teal-300"
              aria-hidden
            />{" "}
            Updating every 2 s
          </span>
        ) : (
          <Button
            variant="outline"
            size="sm"
            className="border-slate-600 bg-transparent text-white hover:bg-slate-800 hover:text-white"
            onClick={async () => {
              await navigator.clipboard?.writeText(asText);
              setCopied(true);
              setTimeout(() => setCopied(false), 2000);
            }}
          >
            {copied ? "Copied" : "Copy log"}
          </Button>
        )}
      </div>
      <div
        className="max-h-[420px] overflow-y-auto font-mono text-xs leading-[1.9]"
        role="log"
        aria-live="off"
      >
        {events.length === 0 && (
          <p className="m-0 text-slate-400">Waiting for the first event…</p>
        )}
        {events.map((e, i) => {
          const last = i === events.length - 1;
          const tone =
            e.level === "error"
              ? "text-red-300"
              : e.level === "warning"
                ? "text-amber-300"
                : live && last
                  ? "text-teal-300"
                  : "text-slate-100";
          return (
            <div key={e.id} className={cn("flex gap-3", tone)}>
              <span className="flex-none text-slate-400">
                {formatClock(e.created_at)}
              </span>
              <span className="min-w-0 break-words">
                <span className="mr-2 text-slate-400">{e.step ?? "job"}</span>
                {e.step && e.message === `${e.step} started`
                  ? "started"
                  : e.message}
              </span>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>
    </section>
  );
}
