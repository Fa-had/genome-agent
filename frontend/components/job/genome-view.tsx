"use client";

import type { Browser } from "igv";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { canRetry, describeError } from "@/lib/api/errors";
import { igvConfig, locus, type Place, type ReferenceDna } from "@/lib/genome-view";
import { useQuery } from "@/lib/use-query";

/** Draws the DNA with IGV.js. The library is large, so it is loaded only when a drawer needs it. */
function Igv({ reference, variant }: { reference: ReferenceDna; variant: Place }) {
  const box = useRef<HTMLDivElement>(null);
  const [browser, setBrowser] = useState<Browser>();
  const [closeUp, setCloseUp] = useState(false);
  const [failed, setFailed] = useState(false);
  const { pos, ref, alt } = variant;

  useEffect(() => {
    const parent = box.current;
    if (!parent) return;
    let remove: (() => void) | undefined;
    let left = false;
    (async () => {
      try {
        const { default: igv } = await import("igv/dist/igv.esm.min.js"); // see lib/igv-esm.d.ts
        if (left) return;
        const created = await igv.createBrowser(parent, igvConfig(reference, { pos, ref, alt }));
        remove = () => igv.removeBrowser(created);
        if (left) remove(); // the user opened another variant while IGV was starting
        else setBrowser(created);
      } catch {
        if (!left) setFailed(true);
      }
    })();
    return () => {
      left = true;
      remove?.();
      setBrowser(undefined);
      setCloseUp(false);
    };
  }, [reference, pos, ref, alt]);

  if (failed) return <p className="m-0 text-[13px] text-slate-600">The genome view could not be drawn.</p>;
  const place = `chr${reference.chrom}:${reference.start}-${reference.end}`;
  return (
    <figure className="m-0">
      <div
        ref={box}
        role="img"
        aria-label={`Reference DNA ${place} with the variant marked at position ${pos}`}
        className="min-h-28 overflow-hidden rounded-lg border border-slate-200"
      />
      <figcaption className="mt-2 text-xs text-slate-600">
        <span className="font-mono">{place}</span> ({reference.genome_build}). The purple mark is the variant.
      </figcaption>
      <Button
        size="sm"
        variant="outline"
        className="mt-3"
        disabled={!browser}
        onClick={() => {
          browser?.search(locus(reference, variant, !closeUp));
          setCloseUp(!closeUp);
        }}
      >
        {closeUp ? "Show ±50 bp" : "Zoom in to the letters"}
      </Button>
    </figure>
  );
}

/** The variant's position ±50 bp (FR-13). A problem here never hides the rest of the drawer. */
export function GenomeView({ jobId, variantId, variant }: { jobId: string; variantId: string; variant: Place }) {
  const { data, error, reload } = useQuery(async () => unwrap(await api.GET("/api/jobs/{job_id}/variants/{variant_id}/reference", {
    params: { path: { job_id: jobId, variant_id: variantId } },
  })), [jobId, variantId]);

  return (
    <section aria-label="Genome view" className="border-t border-slate-200 p-5">
      <h3 className="m-0 mb-3 text-[15px] font-semibold">Genome view</h3>
      {data ? <Igv reference={data} variant={variant} /> : error ? (
        <p className="m-0 text-[13px] text-slate-600">
          {describeError(error)}{" "}
          {canRetry(error.status) && <Button size="sm" variant="outline" onClick={() => reload()}>Retry</Button>}
        </p>
      ) : <Spinner label="Loading reference DNA" />}
    </section>
  );
}
