import createClient from "openapi-fetch";

import { toApiError } from "./errors";
import type { components, paths } from "./types";

// Typed API client. Same-origin: Next rewrites /api/* to the API container, and the
// httpOnly auth cookie travels with every request. Types come from `npm run gen:types`.
export const api = createClient<paths>({ baseUrl: "", credentials: "include" });

export type Job = components["schemas"]["JobOut"];
export type JobEvent = components["schemas"]["EventOut"];
export type EventsResponse = components["schemas"]["EventsOut"];
export type User = components["schemas"]["UserOut"];

/** Unwrap an openapi-fetch result: data, or throw an ApiClientError. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || res.data === undefined) throw toApiError(res.response.status, res.error);
  return res.data;
}

/** Upload a VCF with progress (fetch cannot report upload progress, XHR can). */
export function uploadJob(form: FormData, onProgress: (fraction: number) => void): Promise<Job> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/jobs");
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(toApiError(0, null));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {}
      if (xhr.status === 202) resolve(body as Job);
      else reject(toApiError(xhr.status, body));
    };
    xhr.send(form);
  });
}
