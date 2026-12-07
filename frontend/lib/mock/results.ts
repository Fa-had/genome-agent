// PREVIEW DATA. The variants / stats / claims / papers endpoints (T-17, T-23, T-28) are not built yet,
// so these screens use this sample data. Gene names and positions are illustrative, not real calls.

export type ClinvarClass = "Pathogenic" | "Likely pathogenic" | "Uncertain (VUS)" | "Not in ClinVar" | "Benign";

export type Variant = {
  id: string;
  score: number;
  position: string; // chrom:pos ref>alt
  rsid: string;
  gene: string;
  consequence: string;
  af: number | null;
  clinvar: ClinvarClass;
  stars: number;
  papers: number;
  cadd: number;
  sift: string;
  explanation: { text: string; sources: string[] }[];
  paperList: { score: number; title: string; source: string; year: number }[];
  breakdown: { label: string; points: number }[];
  flags: string[];
  region: string;
};

const claims = (gene: string, vcv: string) => [
  { text: `${gene} takes part in DNA double-strand break repair by homologous recombination.`, sources: ["UNIPROT:P38398"] },
  { text: "This variant is classified Pathogenic in ClinVar with a 3-star review status.", sources: [`VCV:${vcv}`] },
  { text: "It is absent or extremely rare in the gnomAD population database.", sources: ["RS:0000000"] },
];

export const VARIANTS: Variant[] = [
  { id: "v1", score: 14, position: "17:43094464 A>G", rsid: "rs0000000", gene: "BRCA1", consequence: "missense", af: 0.00001, clinvar: "Pathogenic", stars: 3, papers: 5, cadd: 28.1, sift: "del / prob. dam.", explanation: claims("BRCA1", "000012345"),
    paperList: [{ score: 0.82, title: "[Paper title from PubMed]", source: "PMID:12345678", year: 2021 }, { score: 0.77, title: "[Paper title from PubMed]", source: "PMID:23456789", year: 2019 }, { score: 0.71, title: "[Paper title from Europe PMC]", source: "PMID:34567890", year: 2023 }],
    breakdown: [{ label: "Damaging consequence", points: 4 }, { label: "Rare in gnomAD", points: 4 }, { label: "ClinVar pathogenic", points: 5 }, { label: "High CADD", points: 1 }], flags: [], region: "chr17:43,094,414-43,094,514" },
  { id: "v2", score: 13, position: "17:7675088 C>T", rsid: "rs0000001", gene: "TP53", consequence: "missense", af: null, clinvar: "Pathogenic", stars: 2, papers: 5, cadd: 31.0, sift: "del / prob. dam.", explanation: claims("TP53", "000000000"),
    paperList: [{ score: 0.8, title: "[Paper title from PubMed]", source: "PMID:45678901", year: 2020 }], breakdown: [{ label: "Damaging consequence", points: 4 }, { label: "Not seen in gnomAD", points: 4 }, { label: "ClinVar pathogenic", points: 5 }], flags: ["Missing gnomAD frequency"], region: "chr17:7,675,038-7,675,138" },
  { id: "v3", score: 12, position: "3:37025749 G>A", rsid: "rs0000002", gene: "MLH1", consequence: "stop gained", af: 0.00002, clinvar: "Likely pathogenic", stars: 1, papers: 4, cadd: 38.0, sift: "del / prob. dam.", explanation: claims("MLH1", "000056789"),
    paperList: [{ score: 0.76, title: "[Paper title from PubMed]", source: "PMID:56789012", year: 2018 }], breakdown: [{ label: "Damaging consequence", points: 5 }, { label: "Rare in gnomAD", points: 4 }, { label: "ClinVar likely pathogenic", points: 3 }], flags: ["Low ClinVar review status (1 star)"], region: "chr3:37,025,699-37,025,799" },
  { id: "v4", score: 9, position: "19:11105436 C>T", rsid: "rs0000003", gene: "LDLR", consequence: "splice region", af: 0.0003, clinvar: "Uncertain (VUS)", stars: 1, papers: 2, cadd: 22.4, sift: "tol / benign", explanation: claims("LDLR", "000011111"),
    paperList: [{ score: 0.6, title: "[Paper title from Europe PMC]", source: "PMID:67890123", year: 2017 }], breakdown: [{ label: "Splice region", points: 3 }, { label: "Rare in gnomAD", points: 3 }, { label: "High CADD", points: 3 }], flags: ["Variant of uncertain significance"], region: "chr19:11,105,386-11,105,486" },
  { id: "v5", score: 9, position: "7:117559590 ATCT>A", rsid: "rs0000004", gene: "CFTR", consequence: "frameshift", af: 0.0001, clinvar: "Not in ClinVar", stars: 0, papers: 3, cadd: 33.2, sift: "n/a", explanation: [{ text: "CFTR encodes a chloride channel that is important in epithelial cells.", sources: ["UNIPROT:P13569"] }],
    paperList: [{ score: 0.7, title: "[Paper title from PubMed]", source: "PMID:78901234", year: 2022 }], breakdown: [{ label: "Frameshift", points: 5 }, { label: "Rare in gnomAD", points: 4 }], flags: ["Not in ClinVar"], region: "chr7:117,559,540-117,559,640" },
  { id: "v6", score: 8, position: "2:47803500 G>T", rsid: "rs0000005", gene: "MSH2", consequence: "missense", af: 0.0004, clinvar: "Uncertain (VUS)", stars: 1, papers: 1, cadd: 24.0, sift: "del / possibly dam.", explanation: [{ text: "MSH2 is part of the DNA mismatch repair system.", sources: ["UNIPROT:P43246"] }],
    paperList: [], breakdown: [{ label: "Damaging consequence", points: 3 }, { label: "Rare in gnomAD", points: 3 }, { label: "High CADD", points: 2 }], flags: ["Variant of uncertain significance"], region: "chr2:47,803,450-47,803,550" },
  { id: "v7", score: 7, position: "13:32340301 A>C", rsid: "rs0000006", gene: "BRCA2", consequence: "missense", af: 0.0008, clinvar: "Uncertain (VUS)", stars: 1, papers: 2, cadd: 21.5, sift: "del / benign", explanation: [{ text: "BRCA2 helps repair double-strand DNA breaks.", sources: ["UNIPROT:P51587"] }],
    paperList: [], breakdown: [{ label: "Damaging consequence", points: 3 }, { label: "Rare in gnomAD", points: 3 }, { label: "High CADD", points: 1 }], flags: ["Variant of uncertain significance"], region: "chr13:32,340,251-32,340,351" },
];

export const CONSEQUENCE = [
  { label: "intron", n: 698, scored: false }, { label: "missense", n: 412, scored: true }, { label: "synonymous", n: 389, scored: false },
  { label: "3' UTR", n: 201, scored: false }, { label: "splice region", n: 64, scored: true }, { label: "other", n: 63, scored: false },
  { label: "frameshift", n: 9, scored: true }, { label: "stop gained", n: 6, scored: true },
];
export const AF_BINS = [
  { label: "<0.01%", n: 38, rare: true }, { label: "0.01–0.1%", n: 57, rare: true }, { label: "0.1–1%", n: 142, rare: true },
  { label: "1–5%", n: 311, rare: false }, { label: ">5%", n: 1294, rare: false },
];
export const CHROMS = [
  { c: "1", n: 150, s: false }, { c: "2", n: 120, s: true }, { c: "3", n: 100, s: false }, { c: "4", n: 90, s: false }, { c: "5", n: 95, s: false },
  { c: "6", n: 100, s: false }, { c: "7", n: 105, s: true }, { c: "8", n: 70, s: false }, { c: "9", n: 75, s: false }, { c: "10", n: 80, s: false },
  { c: "11", n: 110, s: false }, { c: "12", n: 95, s: false }, { c: "13", n: 45, s: true }, { c: "14", n: 65, s: false }, { c: "15", n: 75, s: false },
  { c: "16", n: 80, s: false }, { c: "17", n: 120, s: true }, { c: "18", n: 40, s: false }, { c: "19", n: 130, s: true }, { c: "20", n: 55, s: false },
  { c: "21", n: 30, s: false }, { c: "22", n: 45, s: false }, { c: "X", n: 50, s: false },
];
