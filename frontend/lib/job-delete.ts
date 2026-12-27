/** The API refuses to delete a job the worker may still be using (409 JOB_RUNNING). */
export function canDelete(state: string): boolean {
  return state !== "queued" && state !== "running";
}

/** 404 counts as deleted: the job is already gone, for example removed in another tab. */
export function isDeleted(status: number): boolean {
  return status === 204 || status === 404;
}

/** The job list without the jobs deleted on this page. */
export function withoutDeleted<T extends { id: string }>(
  jobs: readonly T[],
  deletedIds: ReadonlySet<string>,
): T[] {
  return jobs.filter((job) => !deletedIds.has(job.id));
}
