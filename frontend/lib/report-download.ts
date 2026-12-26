import { ApiClientError } from "./api/errors.ts";

const DOWNLOADS = {
  md: { path: "report?format=md", what: "report", file: "Markdown file", fallback: "job-report.md" },
  pdf: { path: "report?format=pdf", what: "report", file: "PDF", fallback: "job-report.pdf" },
  csv: { path: "variants.csv", what: "variant table", file: "CSV", fallback: "job-variants.csv" },
};
export type DownloadKind = keyof typeof DOWNLOADS;

/** What to tell the user when the request comes back with an error status. */
function failureMessage(kind: DownloadKind, status: number, body: string): string {
  const { what, file } = DOWNLOADS[kind];
  if (status === 401) return "Your session ended. Log in again.";
  if (status === 403) return `You do not have access to this ${what}.`;
  // Both 404s share the code NOT_FOUND, so only the API's message tells them apart (app/api/deps.py).
  if (status === 404 && body.includes("Job not found")) return "This job no longer exists.";
  if (status === 404) return `The ${what} is not ready yet. Try again when the job is finished.`;
  return `The ${file} could not be created. Try again in a moment.`;
}

/**
 * Fetch the report (Markdown or PDF) or the variant table CSV with the login cookie.
 * Throws an Error whose message can be shown to the user as it is.
 */
export async function fetchDownload(
  jobId: string,
  kind: DownloadKind,
  fetcher: typeof fetch = fetch,
): Promise<{ blob: Blob; filename: string }> {
  const { path, fallback } = DOWNLOADS[kind];
  let res: Response;
  let blob: Blob;
  try {
    res = await fetcher(`/api/jobs/${jobId}/${path}`, { credentials: "include" });
    blob = await res.blob();
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  if (!res.ok) throw new ApiClientError(res.status, "DOWNLOAD_FAILED", failureMessage(kind, res.status, await blob.text()));
  // The API builds a safe file name from the job name.
  const header = res.headers.get("Content-Disposition") ?? "";
  return { blob, filename: /filename="([^"]+)"/.exec(header)?.[1] ?? fallback };
}
