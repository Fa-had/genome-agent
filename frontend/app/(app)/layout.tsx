import { Suspense } from "react";

import { AppFooter } from "@/components/shell/app-footer";
import { AppHeader } from "@/components/shell/app-header";
import { AuthGuard } from "@/components/shell/auth-guard";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <Suspense
        fallback={
          <div className="h-15.25 border-b border-slate-200 bg-white" />
        }
      >
        <AppHeader />
      </Suspense>
      <div className="flex flex-1 flex-col">
        <Suspense fallback={null}>
          <AuthGuard>{children}</AuthGuard>
        </Suspense>
      </div>
      <AppFooter />
    </div>
  );
}
