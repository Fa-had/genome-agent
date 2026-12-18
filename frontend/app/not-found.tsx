import { Suspense } from "react";

import { ErrorPage } from "@/components/error-page";
import { AppFooter } from "@/components/shell/app-footer";
import { AppHeader } from "@/components/shell/app-header";

export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col">
      <Suspense fallback={null}>
        <AppHeader />
      </Suspense>
      <div className="flex flex-1 flex-col">
        <ErrorPage status={404} />
      </div>
      <AppFooter />
    </div>
  );
}
