// PREVIEW: the chat API (T-29, T-30) is not built yet. This stand-in answers from the sample data
// and shows how citations and the diagnosis refusal look.

export type ChatMessage =
  | { role: "user"; text: string }
  | { role: "assistant"; parts: { text: string; sources: string[] }[]; verified?: string }
  | { role: "assistant"; refusal: string };

// Personal-risk and diagnosis questions are refused ("will I / the person get ...", "my risk", "diagnose").
// The real refusal is the language model's job (T-29); this is only a stand-in for the preview.
export const DIAGNOSIS =
  /\b(will|would|could|should|am|do i|does (this|it) mean)\b[^?]*\b(i|me|my|he|she|they|person|patient|someone)\b|diagnos|my risk/i;

export const REFUSAL =
  "I can't answer diagnosis or risk questions. This tool is for research only. A genetic counsellor or clinician can interpret results for a person. I can explain what the published evidence says about this variant.";

export function answer(question: string): ChatMessage {
  if (DIAGNOSIS.test(question)) return { role: "assistant", refusal: REFUSAL };
  return {
    role: "assistant",
    parts: [
      { text: "BRCA1 takes part in repairing DNA double-strand breaks by homologous recombination.", sources: ["UNIPROT:P38398"] },
      { text: "The variant 17:43094464 A>G is classified Pathogenic in ClinVar.", sources: ["VCV:000012345"] },
    ],
    verified: "2 of 2 claims verified against sources",
  };
}

export const SUGGESTIONS = ["Which pathway is BRCA1 in?", "Summarise the top 3 papers", "Why is MLH1 ranked third?"];

export const INITIAL: ChatMessage[] = [
  { role: "user", text: "What does BRCA1 do, and why is this variant ranked first?" },
  {
    role: "assistant",
    parts: [
      { text: "BRCA1 takes part in repairing DNA double-strand breaks by homologous recombination.", sources: ["UNIPROT:P38398"] },
      { text: "The variant 17:43094464 A>G is classified Pathogenic in ClinVar.", sources: ["VCV:000012345"] },
      { text: "It ranked first because it is a missense change, extremely rare in gnomAD, scored high by CADD, and already Pathogenic in ClinVar.", sources: ["RS:0000000"] },
    ],
    verified: "3 of 3 claims verified against sources",
  },
];
