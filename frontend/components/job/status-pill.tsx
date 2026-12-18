import { Pill } from "@/components/ui/pill";
import type { Job } from "@/lib/api/client";

export function statusLabel(
  job: Pick<Job, "state" | "steps_done" | "steps_total">,
): string {
  switch (job.state) {
    case "done":
      return "Done";
    case "failed":
      return "Failed";
    case "running":
      return `Running · ${Math.round((100 * job.steps_done) / job.steps_total)}%`;
    default:
      return "Queued";
  }
}

export function StatusPill({
  job,
}: {
  job: Pick<Job, "state" | "steps_done" | "steps_total">;
}) {
  const tone =
    job.state === "done"
      ? "green"
      : job.state === "failed"
        ? "red"
        : job.state === "running"
          ? "sky"
          : "slate";
  return <Pill tone={tone}>{statusLabel(job)}</Pill>;
}
