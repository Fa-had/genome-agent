import createClient from "openapi-fetch";

import { readEvents, type ChatEvent } from "@/lib/chat-stream";
import type { FastaResult } from "@/lib/fasta";
import { isOver } from "@/lib/job-cancel";
import { isDeleted } from "@/lib/job-delete";

import { toApiError } from "./errors";
import type { components, paths } from "./types";

// Typed API client. Same-origin: Next rewrites /api/* to the API container, and the
// httpOnly auth cookie travels with every request. Types come from `npm run gen:types`.
export const api = createClient<paths>({ baseUrl: "", credentials: "include" });

export type Job = components["schemas"]["JobOut"];
export type JobEvent = components["schemas"]["EventOut"];
export type EventsResponse = components["schemas"]["EventsOut"];
export type User = components["schemas"]["UserOut"];
export type BuildCheck = components["schemas"]["BuildCheckOut"];
export type UsageToday = components["schemas"]["UsageTodayOut"];

/** Unwrap an openapi-fetch result: data, or throw an ApiClientError. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || res.data === undefined) throw toApiError(res.response.status, res.error);
  return res.data;
}

/** Delete a job and its file. Success is 204 with no body, so `unwrap` cannot be used here. */
export async function deleteJob(id: string): Promise<void> {
  const { error, response } = await api.DELETE("/api/jobs/{job_id}", { params: { path: { job_id: id } } });
  if (!isDeleted(response.status)) throw toApiError(response.status, error);
}

/** Cancel a queued or running job. A job that is already over is not an error. */
export async function cancelJob(id: string): Promise<void> {
  const { error, response } = await api.POST("/api/jobs/{job_id}/cancel", { params: { path: { job_id: id } } });
  if (!isOver(response.status)) throw toApiError(response.status, error);
}

/** Ask a question about a job. Yields the events of the answer as they arrive. */
export async function* askQuestion(id: string, question: string): AsyncGenerator<ChatEvent> {
  const res = await api.POST("/api/jobs/{job_id}/chat", {
    params: { path: { job_id: id } },
    body: { question },
    parseAs: "stream",
  });
  yield* readEvents(unwrap(res) as ReadableStream<Uint8Array>);
}

/** Upload a VCF with progress (fetch cannot report upload progress, XHR can). */
function sendVcf<T>(
  path: "/api/jobs" | "/api/jobs/build-check",
  form: FormData,
  status: number,
  onProgress: (fraction: number) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", path);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(toApiError(0, null));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {}
      if (xhr.status === status) resolve(body as T);
      else reject(toApiError(xhr.status, body));
    };
    xhr.send(form);
  });
}

export function uploadJob(form: FormData, onProgress: (fraction: number) => void) {
  return sendVcf<Job>("/api/jobs", form, 202, onProgress);
}

export function checkBuild(form: FormData, onProgress: (fraction: number) => void) {
  return sendVcf<BuildCheck>("/api/jobs/build-check", form, 200, onProgress);
}

/** Compare two FASTA files on the server. Plain fetch: openapi-fetch types files as strings. */
export async function compareFasta(a: File, b: File): Promise<FastaResult> {
  const form = new FormData();
  form.append("file_a", a);
  form.append("file_b", b);
  const res = await fetch("/api/tools/fasta-compare", { method: "POST", body: form, credentials: "include" });
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok || !body) throw toApiError(res.status, body);
  return body as FastaResult;
}
