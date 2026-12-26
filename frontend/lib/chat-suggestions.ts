/** Questions the chat can answer from this job: its best ranked genes, and counts the API knows. */
export function suggestQuestions(topVariants: { gene: string | null }[], paperGenes: string[]): string[] {
  // A plain gene symbol only: the chat looks a gene up by its exact name.
  const usable = (gene: string | null) => gene !== null && /^[A-Za-z][\w.-]*$/.test(gene);
  const first = topVariants.map(({ gene }) => gene).find(usable);
  const withPapers = paperGenes.filter(usable);
  const second = withPapers.find((gene) => gene !== first) ?? withPapers[0];
  return [
    ...(first ? [`What is known about the ${first} variant?`] : []),
    ...(second ? [`Which papers discuss ${second}?`] : []),
    "How many variants passed QC?",
    "How many variants are shortlisted?",
  ];
}
