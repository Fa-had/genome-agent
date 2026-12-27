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
