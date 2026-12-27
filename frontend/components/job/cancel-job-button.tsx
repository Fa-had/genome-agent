"use client";

import { useId, useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { cancelJob } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";

/** Cancel button with a confirm dialog. Errors stay in the dialog, so the user can try again. */
export function CancelJobButton({ id, onCancelled }: { id: string; onCancelled: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function open() {
    setError(null);
    dialog.current?.showModal();
  }

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await cancelJob(id);
      onCancelled();
    } catch (e) {
      setError(describeError(e));
      setBusy(false);
    }
  }

  return (
    <>
      <Button variant="danger" size="sm" onClick={open}>
        Cancel analysis
      </Button>
      <dialog
        ref={dialog}
        aria-labelledby={titleId}
        // Esc must not hide the dialog while the request is still running
        onCancel={(e) => busy && e.preventDefault()}
        className="m-auto w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 text-left text-slate-900 shadow-lg backdrop:bg-slate-900/40"
      >
        <h2 id={titleId} className="m-0 text-lg font-semibold">
          Cancel this analysis?
        </h2>
        <p className="mt-2 text-sm text-slate-700">Steps already done are kept.</p>
        {error && (
          <Banner tone="error" className="mt-4">
            {error}
          </Banner>
        )}
        <div className="mt-6 flex justify-end gap-3">
          <Button variant="outline" size="sm" disabled={busy} onClick={() => dialog.current?.close()}>
            Keep running
          </Button>
          <Button variant="danger" size="sm" disabled={busy} onClick={confirm}>
            {busy ? "Cancelling…" : "Cancel analysis"}
          </Button>
        </div>
      </dialog>
    </>
  );
}
