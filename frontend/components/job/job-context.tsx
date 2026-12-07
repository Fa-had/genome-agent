"use client";

import { createContext, useContext } from "react";

import type { Job } from "@/lib/api/client";

export const JobContext = createContext<Job | null>(null);
export function useJob(): Job {
  const job = useContext(JobContext);
  if (!job) throw new Error("useJob must be used inside the results layout");
  return job;
}
