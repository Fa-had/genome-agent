"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api/client";

type State =
  | { kind: "loading" }
  | { kind: "ok" | "degraded"; database: boolean; uploads: boolean }
  | { kind: "down" };

// Proves the whole chain: browser -> Next rewrite -> FastAPI -> Postgres.
export function ApiStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    api
      .GET("/api/health")
      .then(({ data, error }) => {
        if (cancelled) return;
        const h = data ?? error;
        setState(h ? { kind: h.status, database: h.database, uploads: h.uploads } : { kind: "down" });
      })
      .catch(() => {
        if (!cancelled) setState({ kind: "down" });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const label =
    state.kind === "loading"
      ? "Checking the API..."
      : state.kind === "ok"
        ? "API ready"
        : state.kind === "degraded"
          ? `API degraded (database: ${state.database ? "ok" : "down"}, uploads: ${state.uploads ? "ok" : "down"})`
          : "API unreachable";
  const dot =
    state.kind === "ok" ? "bg-emerald-500" : state.kind === "loading" ? "bg-muted-foreground" : "bg-destructive";

  return (
    <div className="inline-flex items-center gap-2 rounded-md border bg-card px-3 py-2 text-sm text-card-foreground">
      <span className={`size-2 rounded-full ${dot}`} aria-hidden />
      <span data-testid="api-status">{label}</span>
    </div>
  );
}
