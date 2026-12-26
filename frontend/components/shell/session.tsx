"use client";

import type { Middleware } from "openapi-fetch";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

import { api, type User } from "@/lib/api/client";

type Session = {
  /** undefined while loading, null when logged out */
  user: User | null | undefined;
  /** the last login check got no answer, so it is not known whether the user is logged in */
  unreachable: boolean;
  reload: () => Promise<void>;
  logout: () => Promise<void>;
};

const SessionContext = createContext<Session>({
  user: undefined,
  unreachable: false,
  reload: async () => {},
  logout: async () => {},
});
export const useSession = () => useContext(SessionContext);

/** The user, null when logged out, undefined when the server gave no answer. */
async function fetchUser(): Promise<User | null | undefined> {
  try {
    const { data, response } = await api.GET("/api/auth/me");
    return data ?? (response.status === 401 ? null : undefined);
  } catch {
    return undefined;
  }
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [unreachable, setUnreachable] = useState(false);

  const show = useCallback((next: User | null | undefined) => {
    setUnreachable(next === undefined);
    if (next !== undefined) setUser(next);
  }, []);
  const reload = useCallback(async () => show(await fetchUser()), [show]);

  const logout = useCallback(async () => {
    await api.POST("/api/auth/logout");
    show(null);
  }, [show]);

  useEffect(() => {
    let alive = true;
    fetchUser().then((next) => alive && show(next));
    // A session that ends while a page is open: AuthGuard then opens the login page.
    const onExpired: Middleware = {
      onResponse({ response, schemaPath }) {
        if (response.status === 401 && !schemaPath.startsWith("/api/auth/")) show(null);
      },
    };
    api.use(onExpired);
    return () => {
      alive = false;
      api.eject(onExpired);
    };
  }, [show]);

  return (
    <SessionContext.Provider value={{ user, unreachable, reload, logout }}>
      {children}
    </SessionContext.Provider>
  );
}

/** Only follow same-site paths after login. */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}
