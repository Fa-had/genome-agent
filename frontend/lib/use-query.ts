"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiClientError, pollAgain, toApiError } from "@/lib/api/errors";

type Options<T> = {
  /** poll every N ms while this returns true (checked on the latest data) */
  pollWhile?: (data: T) => boolean;
  intervalMs?: number;
  enabled?: boolean;
};

/** Minimal data hook: load, optional polling (goes on after a failed poll), manual reload. */
export function useQuery<T>(fetcher: () => Promise<T>, deps: unknown[], opts: Options<T> = {}) {
  const { pollWhile, intervalMs = 2000, enabled = true } = opts;
  const [data, setData] = useState<T | undefined>();
  const [error, setError] = useState<ApiClientError | undefined>();
  const [loading, setLoading] = useState(enabled);
  const fetcherRef = useRef(fetcher);
  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  // The data on screen. A page that is hidden and shown again keeps it, so polling must know it too.
  const lastRef = useRef<T | undefined>(undefined);
  const load = useCallback(async () => {
    try {
      const d = await fetcherRef.current();
      setData(d);
      lastRef.current = d;
      setError(undefined);
      return d;
    } catch (e) {
      const failure = e instanceof ApiClientError ? e : toApiError(0, null);
      setError(failure);
      return failure;
    } finally {
      setLoading(false);
    }
  }, []);

  const tickRef = useRef<() => Promise<unknown>>(load);
  // Also starts the polling again when a failed load had stopped it.
  const reload = useCallback(() => tickRef.current(), []);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      const d = await load();
      if (cancelled) return;
      clearTimeout(timer); // a reload during polling must not start a second loop
      const active = lastRef.current !== undefined && !!pollWhile?.(lastRef.current);
      if (pollAgain(active, d instanceof ApiClientError ? d.status : undefined)) timer = setTimeout(tick, intervalMs);
    };
    tickRef.current = tick;
    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled]);

  return { data, error, loading, reload };
}
