"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { plainHyphens } from "@/lib/variant-display";

/** Renders the report Markdown with the app's typography. */
export function Markdown({ children }: { children: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        h1: (p) => (
          <h1
            className="m-0 mb-1 text-[28px] font-bold tracking-tight"
            {...p}
          />
        ),
        h2: (p) => <h2 className="mb-3 mt-8 text-xl font-semibold" {...p} />,
        h3: (p) => <h3 className="mb-2 mt-6 text-base font-semibold" {...p} />,
        p: (p) => <p className="my-3 text-[15px] leading-relaxed" {...p} />,
        ul: (p) => (
          <ul
            className="my-3 list-disc pl-5 text-[15px] leading-relaxed"
            {...p}
          />
        ),
        ol: (p) => (
          <ol
            className="my-3 list-decimal pl-5 text-[15px] leading-relaxed"
            {...p}
          />
        ),
        blockquote: (p) => (
          <blockquote
            className="my-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 [&_p]:m-0"
            {...p}
          />
        ),
        code: (p) => (
          <code
            className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[13px]"
            {...p}
          />
        ),
        table: (p) => (
          <div className="my-4 overflow-x-auto rounded-lg border border-slate-200">
            <table
              className="w-full border-collapse text-left text-sm [&_tbody_tr:last-child_td]:border-0"
              {...p}
            />
          </div>
        ),
        th: (p) => (
          <th
            className="border-b border-slate-200 bg-slate-50 px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600"
            {...p}
          />
        ),
        td: (p) => (
          <td
            className="border-b border-slate-200 px-4 py-2.5"
            {...p}
          />
        ),
      }}
    >
      {plainHyphens(children)}
    </ReactMarkdown>
  );
}
