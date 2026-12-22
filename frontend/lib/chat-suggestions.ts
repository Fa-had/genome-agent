/** Questions the chat can answer from this job: its best ranked genes, and counts the API knows. */
export function suggestQuestions(topVariants: { gene: string | null }[]): string[] {
  // A plain gene symbol only: the chat looks a gene up by its exact name.
  const genes = topVariants.flatMap(({ gene }) => (gene && /^[A-Za-z][\w.-]*$/.test(gene) ? [gene] : []));
  const [first, second = first] = new Set(genes);
  return [
    ...(first ? [`What is known about the ${first} variant?`, `Which papers discuss ${second}?`] : []),
    "How many variants passed QC?",
    "How many variants are shortlisted?",
  ];
}
