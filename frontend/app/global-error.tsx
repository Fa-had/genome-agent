"use client";

import { Disclaimer } from "@/components/disclaimer";
import { Button } from "@/components/ui/button";

import "./globals.css";

/** Shown when the root layout itself crashes. It replaces that layout, so it needs its own html and body. */
export default function GlobalError({ retry }: { error: Error; retry: () => void }) {
  return (
    <html lang="en">
      <body className="flex min-h-screen flex-col items-start justify-center gap-4 px-8">
        <title>Genome Agent</title>
        <h1 className="m-0 text-[32px] font-bold tracking-tight">Something went wrong on this page</h1>
        <p className="m-0 text-[15px] text-slate-700">Try again in a moment.</p>
        <Button onClick={retry}>Try again</Button>
        <Disclaimer className="text-[13px] text-slate-600" />
      </body>
    </html>
  );
}
