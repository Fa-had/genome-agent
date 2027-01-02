import { formatBytes } from "../format.ts";

export class ApiClientError extends Error {
  // Written out, because Node's test runner cannot read `public` in a constructor.
  status: number;
  code: string;
  line?: number | null;
  reason?: string | null;

  constructor(status: number, code: string, message: string, line?: number | null, reason?: string | null) {
    super(message);
    this.status = status;
    this.code = code;
    this.line = line;
    this.reason = reason;
  }
}

/** Turn whatever the API sent back into an ApiClientError. */
export function toApiError(status: number, body: unknown): ApiClientError {
  const e = (body as { error?: { code?: string; message?: string; line?: number | null; reason?: string | null } } | null)?.error;
  if (e?.code) return new ApiClientError(status, e.code, e.message ?? e.code, e.line, e.reason);
  return new ApiClientError(status, "UNKNOWN", "Something went wrong. Try again in a moment.");
}

/** Failures that can pass by themselves: no connection (0), rate limit, server error. */
export function canRetry(status: number): boolean {
  return status === 0 || status === 429 || status >= 500;
}

/** Poll again? Only while the latest good data is still changing, and not after a refusal such as 401 or 404. */
export function pollAgain(active: boolean, failedStatus?: number): boolean {
  return active && (failedStatus === undefined || canRetry(failedStatus));
}

/** Which full-page error to show. 422 is an ID in the URL that is not a job ID, so nothing can be there. */
export function errorPageFor(status: number): 0 | 401 | 403 | 404 | 500 {
  if (status === 422) return 404;
  return status === 0 || status === 401 || status === 403 || status === 404 ? status : 500;
}

/** Shown over old data while the page polls again: what went wrong this time. */
export function retryingMessage(status: number): string {
  const why = status === 0 ? "Connection lost" : status === 429 ? "Too many requests" : "The server has a problem";
  return `${why}, retrying. What you see may be out of date.`;
}

/** Plain-language message for an error code: what happened and what to do next. */
export function describeError(err: unknown): string {
  if (!(err instanceof ApiClientError)) return "Could not reach the server. Check your connection and try again.";
  switch (err.code) {
    case "INVALID_CREDENTIALS":
      return "Email or password is wrong.";
    case "EMAIL_TAKEN":
      return "An account with this email already exists. Log in instead.";
    case "FILE_TOO_LARGE":
      // The API says which limit: 50 MB for the file, or its size or lines after decompression.
      return `${err.message}. Upload a smaller region, or filter it with bcftools first.`;
    case "RATE_LIMITED":
      return err.message || "Too many requests. Wait a moment and try again.";
    case "NOT_AUTHENTICATED":
      return "Your session ended. Log in again.";
    case "FILE_DELETED":
      return err.message;
    case "DEMO_NOT_AVAILABLE":
      return "The demo file is not installed on this server.";
    default:
      return err.message;
  }
}

export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
export const tooLargeMessage = (bytes: number) =>
  `This file is ${formatBytes(bytes)}. The limit is 50 MB. Upload a smaller region, or filter with bcftools first.`;
