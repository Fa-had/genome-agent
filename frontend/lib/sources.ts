const KINDS: Record<string, string> = {
  PMID: "PubMed paper",
  VCV: "ClinVar record",
  UNIPROT: "UniProt entry",
  RS: "dbSNP record",
};

/** What a source ID points to, in words. Empty for an unknown kind. */
export function sourceKind(id: string): string {
  return KINDS[/^[A-Z]+/.exec(id)?.[0] ?? ""] ?? "";
}

/** Source IDs look like PMID:12345678, VCV:000012345, UNIPROT:P38398 (agents/state.py). */
export function parseSource(id: string): { label: string; url: string | null } {
  // The annotations table stores ClinVar accessions without the colon (VCV000012345).
  const [kind, value = ""] = id.replace(/^VCV(?=\d)/, "VCV:").split(":");
  switch (kind) {
    case "PMID":
      return {
        label: `PMID ${value}`,
        url: /^\d+$/.test(value) ? `https://pubmed.ncbi.nlm.nih.gov/${value}/` : null,
      };
    case "VCV": {
      // ClinVar URLs use the plain number: no leading zeros and no ".3" version suffix.
      const number = /^0*([1-9]\d*)(?:\.\d+)?$/.exec(value)?.[1];
      return {
        label: `VCV${value}`,
        url: number ? `https://www.ncbi.nlm.nih.gov/clinvar/variation/${number}/` : null,
      };
    }
    case "UNIPROT":
      return { label: `UniProt ${value}`, url: `https://www.uniprot.org/uniprotkb/${value}` };
    case "RS":
      return { label: `rs${value}`, url: `https://www.ncbi.nlm.nih.gov/snp/rs${value}` };
    default:
      return { label: id, url: null };
  }
}
