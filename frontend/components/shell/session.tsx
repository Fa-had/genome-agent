"use client";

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
  reload: () => Promise<void>;
  logout: () => Promise<void>;
};

const SessionContext = createContext<Session>({
  user: undefined,
  reload: async () => {},
  logout: async () => {},
});
export const useSession = () => useContext(SessionContext);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null | undefined>(undefined);

  const reload = useCallback(async () => {
    try {
      const { data } = await api.GET("/api/auth/me");
      setUser(data ?? null);
    } catch {
      setUser(null);
    }
  }, []);

  const logout = useCallback(async () => {
    await api.POST("/api/auth/logout");
    setUser(null);
  }, []);

  useEffect(() => {
    let alive = true;
    api
      .GET("/api/auth/me")
      .then(({ data }) => alive && setUser(data ?? null))
      .catch(() => alive && setUser(null));
    return () => {
      alive = false;
    };
  }, []);

  return (
    <SessionContext.Provider value={{ user, reload, logout }}>
      {children}
    </SessionContext.Provider>
  );
}

/** Only follow same-site paths after login. */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}
