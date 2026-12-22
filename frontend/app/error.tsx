"use client";

import { ErrorPage } from "@/components/error-page";
import { AppFooter } from "@/components/shell/app-footer";

/** Shown when a page crashes. Without it Next.js shows its own page, which has no disclaimer. */
export default function PageError({ retry }: { error: Error; retry: () => void }) {
  return (
    <div className="flex min-h-screen flex-col">
      <ErrorPage status="crash" onRetry={retry} />
      <AppFooter />
    </div>
  );
}
