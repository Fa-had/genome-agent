"use client";

import { useId, useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { deleteJob, type Job } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { canDelete } from "@/lib/job-delete";

/** Delete button with a confirm dialog. Errors stay in the dialog, so the user can try again. */
export function DeleteJobButton({
  job,
  onDeleted,
}: {
  job: Pick<Job, "id" | "name" | "state">;
  onDeleted: (id: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const deletable = canDelete(job.state);

  function open() {
    setError(null);
    dialog.current?.showModal();
  }

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await deleteJob(job.id);
      toast("Job deleted.");
      onDeleted(job.id);
    } catch (e) {
      setError(describeError(e));
      setBusy(false);
    }
  }

  return (
    <>
      <Button
        variant="danger"
        size="sm"
        aria-label={`Delete ${job.name}`}
        disabled={!deletable}
        title={
          deletable ? undefined : "You can delete this job once it has finished"
        }
        onClick={open}
      >
        Delete
      </Button>
      <dialog
        ref={dialog}
        aria-labelledby={titleId}
        // Esc must not hide the dialog while the request is still running
        onCancel={(e) => busy && e.preventDefault()}
        className="m-auto w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 text-left text-slate-900 shadow-lg backdrop:bg-slate-900/40"
      >
        <h2 id={titleId} className="m-0 text-lg font-semibold">
          Delete this job and its file?
        </h2>
        <p className="mt-2 text-sm wrap-break-word text-slate-700">
          <strong>{job.name}</strong> and its results will be removed. This
          cannot be undone.
        </p>
        {error && (
          <Banner tone="error" className="mt-4">
            {error}
          </Banner>
        )}
        <div className="mt-6 flex justify-end gap-3">
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => dialog.current?.close()}
          >
            Cancel
          </Button>
          <Button variant="danger" size="sm" disabled={busy} onClick={confirm}>
            {busy ? "Deleting…" : "Delete job"}
          </Button>
        </div>
      </dialog>
    </>
  );
}
