/** The API writes this as the job's error, see POST /api/jobs/{id}/cancel. */
export const CANCELLED = "Cancelled by you";

/** Only a job that waits or runs can be cancelled; any other state gives 409 INVALID_STATE. */
export function canCancel(state: string): boolean {
  return state === "queued" || state === "running";
}

/** 409 also ends the dialog: the job finished or was cancelled in another tab, so show its real state. */
export function isOver(status: number): boolean {
  return status === 200 || status === 409;
}

/** The text under the step where the job stopped. A cancel is not a failure of the step. */
export function stoppedDetail(error?: string | null): string {
  return error === CANCELLED ? CANCELLED : `Failed: ${error ?? "see the log"}`;
}

/** The heading of a stopped job. A job that was cancelled in the queue never was at a step. */
export function stoppedTitle(error: string | null | undefined, events: { message: string }[], step: string): string {
  if (error !== CANCELLED) return `The job stopped at ${step}`;
  // The worker writes this event when it takes the job, see execute() in worker/main.py.
  const started = events.some((e) => e.message.startsWith("job started"));
  return started ? `You cancelled the job at ${step}` : "You cancelled the job before it started";
}
