import { Check } from "lucide-react";

import { Card, CardTitle } from "@/components/ui/card";
import type { Job, JobEvent } from "@/lib/api/client";
import { stoppedDetail } from "@/lib/job-cancel";
import { PIPELINE } from "@/lib/pipeline";
import { cn } from "@/lib/utils";

type StepState = "done" | "current" | "failed" | "pending";

/** The last message each step wrote (not the "started" line): the detail under its title. */
function lastMessages(events: JobEvent[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const e of events)
    if (e.step && !e.message.endsWith(" started") && e.level !== "warning")
      out[e.step] = e.message;
  return out;
}

export function PipelineSteps({
  state,
  stepsDone,
  error,
  events,
  className,
}: {
  state: Job["state"];
  stepsDone: number;
  error?: string | null;
  events: JobEvent[];
  className?: string;
}) {
  const messages = lastMessages(events);
  const waiting = state === "queued";

  return (
    <Card className={cn("p-6", className)}>
      <CardTitle className="mb-5">Pipeline</CardTitle>
      <ol className="m-0 list-none p-0">
        {PIPELINE.map((step, i) => {
          let s: StepState = "pending";
          if (state === "done" || i < stepsDone) s = "done";
          else if (i === stepsDone && state === "failed") s = "failed";
          else if (i === stepsDone && state === "running") s = "current";

          let detail: string = step.detail;
          if (s === "done") detail = messages[step.key] ?? step.detail;
          else if (s === "failed") detail = stoppedDetail(error);
          else if (s === "current") detail = messages[step.key] ?? step.detail;
          else if (state === "failed" || waiting) detail = "Not started";

          return (
            <li key={step.key} className="relative flex gap-3.5 pb-5 last:pb-0">
              {i < PIPELINE.length - 1 && (
                <span
                  className="absolute left-[13px] top-7 h-[calc(100%-20px)] w-0.5 bg-slate-300"
                  aria-hidden
                />
              )}
              <span
                className={cn(
                  "relative z-10 flex size-7 flex-none items-center justify-center rounded-full border-2 bg-white text-xs font-semibold",
                  s === "done" && "border-teal-700 bg-teal-700 text-white",
                  s === "current" && "border-teal-700 text-teal-700",
                  s === "failed" && "border-red-700 bg-red-700 text-white",
                  s === "pending" && "border-slate-300 text-slate-600",
                )}
              >
                {s === "done" ? (
                  <Check className="size-3.5" aria-hidden />
                ) : s === "failed" ? (
                  "!"
                ) : (
                  i + 1
                )}
              </span>
              <div className="min-w-0">
                <p
                  className={cn(
                    "m-0 text-sm font-semibold",
                    s === "current" && "text-teal-700",
                    s === "failed" && "text-red-800",
                    s === "pending" && "text-slate-700",
                  )}
                >
                  {step.title}
                  <span className="sr-only">
                    {" "}
                    (
                    {s === "done"
                      ? "done"
                      : s === "current"
                        ? "in progress"
                        : s === "failed"
                          ? "failed"
                          : "not started"}
                    )
                  </span>
                </p>
                <p
                  className={cn(
                    "m-0 mt-0.5 text-xs",
                    s === "failed" ? "text-red-800" : "text-slate-600",
                  )}
                >
                  {detail}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
