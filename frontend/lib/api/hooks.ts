"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, unwrap, type EventsResponse, type Job, type JobEvent, type UsageToday } from "@/lib/api/client";
import { ApiClientError, canRetry, toApiError } from "@/lib/api/errors";
import { useQuery } from "@/lib/use-query";

const ACTIVE = (state: string) => state === "queued" || state === "running";

/** The user's jobs. Refreshes every 4 s while any job is still queued or running. */
export function useJobs() {
  return useQuery<Job[]>(async () => unwrap(await api.GET("/api/jobs")), [], {
    pollWhile: (jobs) => jobs.some((j) => ACTIVE(j.state)),
    intervalMs: 4000,
  });
}

/** Free AI quota used today (UTC), per provider. Loaded once per dashboard visit. */
export function useUsageToday() {
  return useQuery<UsageToday>(async () => unwrap(await api.GET("/api/usage/today")), []);
}

export type Progress = Pick<EventsResponse, "state" | "step" | "steps_done" | "steps_total" | "error">;

/**
 * One job plus its event log. Polls /events?after=<last id> every 2 s while the job is
 * queued or running, so a page refresh (after=0) still shows the whole history (FR-09).
 * A failed poll sets `error` and is tried again; the next good one clears it.
 */
export function useJobProgress(id: string) {
  const [job, setJob] = useState<Job | undefined>();
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [progress, setProgress] = useState<Progress | undefined>();
  const [error, setError] = useState<ApiClientError | undefined>();
  const lastId = useRef(0);

  const loadJob = useCallback(async () => {
    const j = unwrap(await api.GET("/api/jobs/{job_id}", { params: { path: { job_id: id } } }));
    setJob(j);
    return j;
  }, [id]);

  const pollEvents = useCallback(async () => {
    const res = unwrap(
      await api.GET("/api/jobs/{job_id}/events", { params: { path: { job_id: id }, query: { after: lastId.current } } }),
    );
    if (res.events.length) {
      lastId.current = res.events[res.events.length - 1].id;
      setEvents((prev) => [...prev, ...res.events]);
    }
    setProgress({ state: res.state, step: res.step, steps_done: res.steps_done, steps_total: res.steps_total, error: res.error });
    return res;
  }, [id]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    (async () => {
      try {
        let current = await loadJob();
        let res = await pollEvents();
        const tick = async () => {
          try {
            res = await pollEvents();
            if (res.state !== current.state) current = await loadJob();
            else if (ACTIVE(res.state) && current.queue_position != null) current = await loadJob(); // position changes
            setError(undefined);
            if (!cancelled && ACTIVE(res.state)) timer = setTimeout(tick, 2000);
          } catch (e) {
            if (cancelled) return;
            const failure = e instanceof ApiClientError ? e : toApiError(0, null);
            setError(failure);
            if (canRetry(failure.status)) timer = setTimeout(tick, 2000);
          }
        };
        if (!cancelled && ACTIVE(res.state)) timer = setTimeout(tick, 2000);
      } catch (e) {
        if (!cancelled) setError(e instanceof ApiClientError ? e : toApiError(0, null));
      }
    })();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [id, loadJob, pollEvents]);

  return { job, events, progress, error };
}
