import { useState } from "react";

import { fetchDownload, type DownloadKind } from "@/lib/report-download";

/** Saves a job file. Not a plain link: a failed request would open the API's error instead of this page. */
export function useDownload(id: string) {
  const [busy, setBusy] = useState<DownloadKind | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function download(kind: DownloadKind, name?: string) {
    setBusy(kind);
    setError(null);
    try {
      const { blob, filename } = await fetchDownload(id, kind);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = name ?? filename;
      link.click();
      // Give the browser time to start saving before the URL goes away.
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return { busy, error, download };
}
