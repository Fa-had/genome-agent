"use client";

import { Download } from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { ErrorPage } from "@/components/error-page";
import { JobContext } from "@/components/job/job-context";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { buttonClass } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { api, unwrap } from "@/lib/api/client";
import { formatDuration, formatNumber } from "@/lib/format";
import { useQuery } from "@/lib/use-query";
import { cn } from "@/lib/utils";

const TABS = [
  { slug: "summary", label: "Summary" },
  { slug: "variants", label: "Variants" },
  { slug: "chat", label: "Chat" },
  { slug: "report", label: "Report" },
];

export default function ResultsLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { id } = useParams<{ id: string }>();
  const pathname = usePathname();
  const router = useRouter();
  const { data: job, error } = useQuery(
    async () =>
      unwrap(
        await api.GET("/api/jobs/{job_id}", {
          params: { path: { job_id: id } },
        }),
      ),
    [id],
  );

  useEffect(() => {
    if (job && job.state !== "done") router.replace(`/jobs/${id}`); // results exist only for finished jobs
  }, [job, id, router]);

  if (error) return <ErrorPage status={error.status} />;
  if (!job || job.state !== "done") {
    return (
      <main className="mx-auto w-full max-w-336 px-8 py-10">
        <Spinner label="Loading results" />
      </main>
    );
  }

  const took = formatDuration(job.started_at, job.finished_at);
  const meta = [
    job.genome_build,
    job.filename,
    job.n_passed_qc != null
      ? `${formatNumber(job.n_passed_qc)} variants passed QC`
      : null,
    took ? `Done in ${took}` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <JobContext.Provider value={job}>
      <div className="border-b border-slate-200 bg-white">
        <div className="mx-auto w-full max-w-336 px-8 pt-8">
          <Breadcrumb
            items={[{ label: "Dashboard", href: "/" }, { label: job.name }]}
          />
          <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="m-0 text-[32px] font-bold tracking-tight">
                {job.name}
              </h1>
              <p className="mb-0 mt-1.5 font-mono text-[13px] text-slate-600">
                {meta}
              </p>
            </div>
            <a
              href={`/api/jobs/${job.id}/report?format=md`}
              download={`${job.name}.md`}
              className={buttonClass({})}
            >
              <Download className="size-4" aria-hidden /> Download report
            </a>
          </div>
          <nav aria-label="Results" className="mt-5 flex gap-1">
            {TABS.map((t) => {
              const href = `/jobs/${id}/${t.slug}`;
              const active = pathname === href;
              return (
                <Link
                  key={t.slug}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "-mb-px border-b-2 px-4 py-3 text-sm no-underline",
                    active
                      ? "border-teal-700 font-semibold text-teal-700"
                      : "border-transparent font-medium text-slate-700 hover:text-slate-900",
                  )}
                >
                  {t.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>
      {children}
    </JobContext.Provider>
  );
}
