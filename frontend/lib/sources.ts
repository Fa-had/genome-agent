/** Source IDs look like PMID:12345678, VCV:000012345, UNIPROT:P38398 (agents/state.py). */
export function parseSource(id: string): { label: string; url: string | null } {
  const [kind, value = ""] = id.split(":");
  switch (kind) {
    case "PMID":
      return { label: `PMID ${value}`, url: `https://pubmed.ncbi.nlm.nih.gov/${value}/` };
    case "VCV":
      return { label: `VCV${value}`, url: `https://www.ncbi.nlm.nih.gov/clinvar/variation/${Number(value) || value}/` };
    case "UNIPROT":
      return { label: `UniProt ${value}`, url: `https://www.uniprot.org/uniprotkb/${value}` };
    case "RS":
      return { label: `rs${value}`, url: `https://www.ncbi.nlm.nih.gov/snp/rs${value}` };
    default:
      return { label: id, url: null };
  }
}
