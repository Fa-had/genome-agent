"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useSession } from "@/components/shell/session";
import { Spinner } from "@/components/ui/spinner";

/** Show the page only to a logged-in user; otherwise go to /login and come back afterwards. */
export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (user === null)
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [user, router, pathname]);

  if (!user) {
    return (
      <div className="flex flex-1 items-center justify-center p-10">
        <Spinner label="Checking your session" />
      </div>
    );
  }
  return <>{children}</>;
}
