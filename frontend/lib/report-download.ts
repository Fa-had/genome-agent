/** What to tell the user when the PDF request comes back with an error status. */
function failureMessage(status: number, body: string): string {
  if (status === 401) return "Your session ended. Log in again.";
  if (status === 403) return "You do not have access to this report.";
  // Both 404s share the code NOT_FOUND, so only the API's message tells them apart (app/api/deps.py).
  if (status === 404 && body.includes("Job not found")) return "This job no longer exists.";
  if (status === 404) return "The report is not ready yet. Try again when the job is finished.";
  return "The PDF could not be created. Try again in a moment.";
}

/**
 * Fetch the PDF report with the login cookie, like the Markdown report.
 * Throws an Error whose message can be shown to the user as it is.
 */
export async function fetchReportPdf(
  jobId: string,
  fetcher: typeof fetch = fetch,
): Promise<{ blob: Blob; filename: string }> {
  let res: Response;
  let blob: Blob;
  try {
    res = await fetcher(`/api/jobs/${jobId}/report?format=pdf`, { credentials: "include" });
    blob = await res.blob();
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw new Error(failureMessage(res.status, await blob.text()));
  // The API builds a safe file name from the job name.
  const header = res.headers.get("Content-Disposition") ?? "";
  return { blob, filename: /filename="([^"]+)"/.exec(header)?.[1] ?? "job-report.pdf" };
}
