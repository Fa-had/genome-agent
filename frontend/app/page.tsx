import { ApiStatus } from "@/components/api-status";

export default function Home() {
  return (
    <main className="space-y-6">
      <div className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">Genome Agent</h1>
        <p className="max-w-2xl text-muted-foreground">
          Upload a VCF file, get a prioritised variant shortlist and a report
          where every sentence cites a real source. For research and education
          only.
        </p>
      </div>
      <ApiStatus />
    </main>
  );
}
