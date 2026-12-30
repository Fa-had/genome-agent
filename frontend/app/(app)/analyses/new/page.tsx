"use client";

import { ArrowRight, ChevronRight, FileText, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { checkBuild, uploadJob, type BuildCheck } from "@/lib/api/client";
import {
  ApiClientError,
  MAX_UPLOAD_BYTES,
  describeError,
  tooLargeMessage,
} from "@/lib/api/errors";
import { formatBytes, stripExtension } from "@/lib/format";
import { nameForFile, settingsProblem } from "@/lib/new-analysis";
import { PIPELINE } from "@/lib/pipeline";
import { cn } from "@/lib/utils";

type Problem = { title: string; lines: string[]; hint?: string };

function problemFor(err: unknown): Problem {
  if (err instanceof ApiClientError && err.code === "INVALID_VCF") {
    return {
      title: "This file is not a valid VCF",
      lines: [err.line ? `Line ${err.line}: ${err.message}` : err.message],
      hint: "Fix this and upload again. Only the first problem is shown, so later lines may need fixing too. A VCF starts with ##fileformat=VCFv4.x and a #CHROM header line.",
    };
  }
  if (err instanceof ApiClientError && err.code === "FILE_TOO_LARGE") {
    return { title: "This file is too large", lines: [describeError(err)] };
  }
  if (err instanceof ApiClientError && err.code === "UNSUPPORTED_BUILD") {
    return { title: "Unsupported genome build", lines: [describeError(err)] };
  }
  return { title: "The upload did not work", lines: [describeError(err)] };
}

export default function NewAnalysisPage() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [buildCheck, setBuildCheck] = useState<BuildCheck | null>(null);
  const [build, setBuild] = useState("");
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  const [name, setName] = useState("");
  const [nameFromFile, setNameFromFile] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [minQual, setMinQual] = useState("30");
  const [minDp, setMinDp] = useState("10");
  const [shortlist, setShortlist] = useState("20");
  const [passOnly, setPassOnly] = useState(true);
  const [confirmed, setConfirmed] = useState(false);

  const [progress, setProgress] = useState<number | null>(null);

  function choose(f: File | undefined | null) {
    if (progress !== null) return;
    setProblem(null);
    setBuildCheck(null);
    setBuild("");
    if (!f) {
      setFile(null);
      return;
    }
    if (!/\.(vcf|vcf\.gz)$/i.test(f.name)) {
      setFile(null);
      setProblem({
        title: "This is not a VCF file",
        lines: [`${f.name} does not end in .vcf or .vcf.gz.`],
      });
      return;
    }
    if (f.size > MAX_UPLOAD_BYTES) {
      setFile(null);
      setProblem({
        title: "This file is too large",
        lines: [tooLargeMessage(f.size)],
      });
      return;
    }
    setFile(f);
    setName(nameForFile(name, nameFromFile, f.name));
    setNameFromFile(stripExtension(f.name));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !confirmed || uploading || (buildCheck && !build)) return;
    const wrong = settingsProblem({ minQual, minDp, shortlist });
    if (wrong) {
      setShowAdvanced(true); // the field may be hidden
      setProblem({ title: "Check the Advanced QC settings", lines: [wrong] });
      return;
    }
    const form = new FormData();
    form.set("file", file);
    form.set("no_patient_data", "true");
    if (name.trim()) form.set("name", name.trim());
    form.set("pass_only", String(passOnly));
    if (minQual !== "") form.set("min_qual", minQual);
    if (minDp !== "") form.set("min_dp", minDp);
    if (shortlist !== "") form.set("shortlist_size", shortlist);
    setProblem(null);
    setProgress(0);
    try {
      if (!buildCheck) {
        const result = await checkBuild(form, setProgress);
        setBuildCheck(result);
        setBuild(result.build ?? "");
        return;
      }
      form.set("confirmed_build", build);
      const job = await uploadJob(form, setProgress);
      router.push(`/jobs/${job.id}`);
    } catch (err) {
      setProblem(problemFor(err));
    } finally {
      setProgress(null);
    }
  }

  const uploading = progress !== null;

  return (
    <main className="mx-auto w-full max-w-295 px-8 py-10">
      <Breadcrumb
        items={[{ label: "Dashboard", href: "/" }, { label: "New analysis" }]}
      />
      <h1 className="mb-1.5 mt-2 text-[32px] font-bold tracking-tight">
        New analysis
      </h1>
      <p className="mb-6 mt-0 text-[15px] text-slate-600">
        Upload one VCF. We detect the genome build, run QC, and build a cited
        report.
      </p>

      <form
        onSubmit={submit}
        className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]"
      >
        <div className="flex min-w-0 flex-col gap-6">
          <Card className="p-6">
            <CardTitle className="mb-4">1. Choose a file</CardTitle>
            {problem && (
              <Banner tone="error" className="mb-4">
                <p className="m-0 font-semibold">{problem.title}</p>
                {problem.lines.map((l, i) => (
                  <p key={i} className="m-0 mt-1 font-mono text-[13px]">
                    {l}
                  </p>
                ))}
                {problem.hint && (
                  <p className="m-0 mt-2 text-[13px]">{problem.hint}</p>
                )}
              </Banner>
            )}
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                choose(e.dataTransfer.files[0]);
              }}
              className={cn(
                "flex flex-col items-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center",
                dragging
                  ? "border-teal-700 bg-teal-50"
                  : "border-slate-300 bg-slate-50",
              )}
            >
              <Upload className="size-9 text-teal-700" aria-hidden />
              <p className="m-0 mt-1 text-base font-semibold">
                Drag and drop your VCF here
              </p>
              <p className="m-0 text-[13px] text-slate-600">
                .vcf or .vcf.gz · up to 50 MB · human, GRCh37 or GRCh38
              </p>
              <input
                ref={inputRef}
                id="vcf"
                type="file"
                accept=".vcf,.gz"
                disabled={uploading}
                className="sr-only"
                onChange={(e) => choose(e.target.files?.[0])}
              />
              <Button
                variant="outline-teal"
                className="mt-2"
                disabled={uploading}
                onClick={() => inputRef.current?.click()}
              >
                Browse files
              </Button>
            </div>
            {file && (
              <div
                className="mt-4 flex items-center gap-3 rounded-lg border border-teal-200 bg-teal-50 px-4 py-3"
                data-testid="chosen-file"
              >
                <FileText
                  className="size-5 flex-none text-slate-700"
                  aria-hidden
                />
                <span className="min-w-0 truncate font-mono text-[13px] font-medium">
                  {file.name}
                </span>
                <span className="flex-none text-xs text-slate-600">
                  {formatBytes(file.size)}
                </span>
                <button
                  type="button"
                  aria-label="Remove file"
                  className="ml-auto flex size-8 flex-none items-center justify-center rounded-md text-slate-700 hover:bg-teal-100"
                  onClick={() => {
                    choose(null);
                    if (inputRef.current) inputRef.current.value = "";
                  }}
                  disabled={uploading}
                >
                  <X className="size-4" aria-hidden />
                </button>
              </div>
            )}
          </Card>

          <Card className="p-6">
            <CardTitle className="mb-4">2. Name and settings</CardTitle>
            <Field label="Analysis name" htmlFor="name">
              <Input
                id="name"
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. BRCA panel"
              />
            </Field>
            <button
              type="button"
              aria-expanded={showAdvanced}
              onClick={() => setShowAdvanced((s) => !s)}
              className="mt-4 flex min-h-11 items-center gap-1.5 text-sm font-semibold text-teal-700"
            >
              <ChevronRight
                className={cn(
                  "size-4 transition-transform",
                  showAdvanced && "rotate-90",
                )}
                aria-hidden
              />
              Advanced QC settings
            </button>
            {showAdvanced && (
              <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
                <div className="grid gap-4 sm:grid-cols-3">
                  <Field label="Min QUAL" htmlFor="qual">
                    <Input
                      id="qual"
                      type="number"
                      min={0}
                      step="any"
                      value={minQual}
                      onChange={(e) => setMinQual(e.target.value)}
                    />
                  </Field>
                  <Field label="Min depth (DP)" htmlFor="dp">
                    <Input
                      id="dp"
                      type="number"
                      min={0}
                      value={minDp}
                      onChange={(e) => setMinDp(e.target.value)}
                    />
                  </Field>
                  <Field label="Shortlist size" htmlFor="shortlist">
                    <Input
                      id="shortlist"
                      type="number"
                      min={1}
                      max={100}
                      value={shortlist}
                      onChange={(e) => setShortlist(e.target.value)}
                    />
                  </Field>
                </div>
                <p className="m-0 mt-2 text-xs text-slate-600">
                  0 switches the QUAL or depth check off, also for variants without a value. An empty
                  field uses the default (30 and 10).
                </p>
                <Checkbox
                  id="pass"
                  className="mt-4"
                  checked={passOnly}
                  onChange={(e) => setPassOnly(e.target.checked)}
                  label="Keep only FILTER = PASS"
                />
              </div>
            )}
            <hr className="my-5 border-slate-200" />
            <Checkbox
              id="confirm"
              aria-describedby="upload-privacy"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
              label={
                <>
                  I confirm this file contains{" "}
                  <strong>only public or anonymised data</strong> and no real
                  patient data.
                </>
              }
            />
            <div id="upload-privacy" className="mt-3 space-y-2 text-[13px] text-slate-600">
              <p className="m-0">
                When annotation and AI features are enabled, variant IDs may be
                sent to MyVariant.info, Ensembl VEP and the configured language
                model providers.
              </p>
              <p className="m-0">
                The genome view fetches reference DNA from UCSC by position.
              </p>
              <p className="m-0">
                After 7 days, only the uploaded VCF file is deleted. The job,
                its results, report and chat stay.
              </p>
            </div>
          </Card>

          {buildCheck && (
            <Card className="space-y-3 p-5">
              <CardTitle>Confirm genome build</CardTitle>
              <p className="m-0 text-sm text-slate-700">
                {buildCheck.build ? `Suggested build: ${buildCheck.build}` : "Choose the reference used to create this VCF."}
              </p>
              <p className="m-0 text-sm text-slate-600">{buildCheck.evidence}</p>
              {buildCheck.warnings.map((warning) => (
                <Banner key={warning} tone="warning">{warning}</Banner>
              ))}
              <Field label="Genome build" htmlFor="genome-build">
                <Select id="genome-build" value={build} disabled={uploading} onChange={(e) => setBuild(e.target.value)}>
                  <option value="">Select a genome build</option>
                  <option value="GRCh37">GRCh37</option>
                  <option value="GRCh38">GRCh38</option>
                </Select>
              </Field>
            </Card>
          )}

          {uploading && (
            <div role="status" aria-live="polite">
              <div className="h-2 overflow-hidden rounded-full bg-slate-200">
                <div
                  className="h-full rounded-full bg-teal-700 transition-[width]"
                  style={{ width: `${Math.round((progress ?? 0) * 100)}%` }}
                />
              </div>
              <p className="mb-0 mt-2 text-[13px] text-slate-600">
                {(progress ?? 0) < 1
                  ? `Uploading… ${Math.round((progress ?? 0) * 100)}%`
                  : "Checking the file…"}
              </p>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-5">
            <Button type="submit" disabled={!file || !confirmed || uploading || (!!buildCheck && !build)}>
              {uploading ? (
                "Uploading…"
              ) : (
                <>
                  {buildCheck ? "Confirm build and start" : "Check genome build"}{" "}
                  <ArrowRight className="size-4" aria-hidden />
                </>
              )}
            </Button>
            <Link href="/" className="text-sm font-semibold underline">
              Cancel
            </Link>
          </div>
        </div>

        <Card className="p-6">
          <CardTitle className="mb-4">What happens next</CardTitle>
          <ol className="m-0 flex list-none flex-col gap-4 p-0">
            {PIPELINE.map((s, i) => (
              <li key={s.title} className="flex gap-3">
                <span className="flex size-6 flex-none items-center justify-center rounded-full bg-teal-50 text-xs font-semibold text-teal-700">
                  {i + 1}
                </span>
                <span>
                  <strong className="block text-sm font-semibold">
                    {s.title}
                  </strong>
                  <span className="text-[13px] text-slate-600">{s.detail}</span>
                </span>
              </li>
            ))}
          </ol>
        </Card>
      </form>
    </main>
  );
}
