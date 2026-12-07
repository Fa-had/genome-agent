import { DATA_SOURCES, DISCLAIMER } from "@/components/disclaimer";

export function AppFooter() {
  return (
    <footer className="flex flex-wrap justify-between gap-4 border-t border-slate-200 bg-white px-8 py-5 text-[13px] text-slate-600">
      <span>{DISCLAIMER}</span>
      <span>{DATA_SOURCES}</span>
    </footer>
  );
}
