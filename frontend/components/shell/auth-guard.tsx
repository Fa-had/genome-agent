"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { ErrorPage } from "@/components/error-page";
import { useSession } from "@/components/shell/session";
import { Spinner } from "@/components/ui/spinner";

/** Show the page only to a logged-in user; otherwise go to /login and come back afterwards. */
export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, unreachable, reload } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (user === null && !unreachable)
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [user, unreachable, router, pathname]);

  if (!user && unreachable) return <ErrorPage status={0} onRetry={() => void reload()} />;
  if (!user) {
    return (
      <div className="flex flex-1 items-center justify-center p-10">
        <Spinner label="Checking your session" />
      </div>
    );
  }
  return <>{children}</>;
}
