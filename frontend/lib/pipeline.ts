// The 8 backend steps, in order (agents/state.py STEPS). Keep the names in sync.
export const PIPELINE = [
  { key: "read_vcf", title: "Read VCF", detail: "Parse records and check the format" },
  { key: "detect_build", title: "Detect genome build", detail: "GRCh37 or GRCh38" },
  { key: "qc_filter", title: "Quality control", detail: "FILTER, QUAL and depth" },
  { key: "annotate", title: "Annotate", detail: "Gene, effect, gnomAD, ClinVar, CADD" },
  { key: "rank", title: "Prioritise", detail: "Rule-based score and shortlist" },
  { key: "papers", title: "Find literature", detail: "PubMed and Europe PMC" },
  { key: "explain", title: "Interpret", detail: "Free LLM, cited claims" },
  { key: "verify_report", title: "Verify and build report", detail: "Citation check, PDF and Markdown" },
] as const;

export const ANNOTATION_STEPS_DONE = PIPELINE.findIndex(({ key }) => key === "annotate") + 1;

export type StepKey = (typeof PIPELINE)[number]["key"];

// Shown on the "New analysis" page (the user-facing summary of what happens).
export const WHAT_HAPPENS_NEXT = [
  { title: "Validate", detail: "Check format and detect GRCh37 / GRCh38" },
  { title: "Quality control", detail: "Filter by PASS, QUAL and depth" },
  { title: "Annotate", detail: "Gene, effect, gnomAD AF, ClinVar, CADD" },
  { title: "Prioritise", detail: "Rule-based score, shortlist" },
  { title: "Find literature", detail: "PubMed and Europe PMC, ranked" },
  { title: "Interpret", detail: "Plain-language explanation with sources" },
  { title: "Verify citations", detail: "Unsupported claims are dropped" },
  { title: "Build report", detail: "PDF and Markdown, ready to chat" },
];
