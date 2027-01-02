"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { Spinner } from "@/components/ui";
import { disablePush } from "@/lib/push";
import { api, ApiError } from "@/lib/api";
import { realtime } from "@/lib/realtime";
import type { Role, User } from "@/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  refresh: () => Promise<User | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function homeFor(user: Pick<User, "role" | "must_change_password">): string {
  if (user.must_change_password) return "/change-password";
  return user.role === "admin" ? "/admin/dashboard" : "/employee/dashboard";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const me = await api<User>("/auth/me");
      setUser(me);
      return me;
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) console.error(err);
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      // Stop this phone ringing for the person who is logging out (shared phones).
      await disablePush().catch(() => undefined);
      await api("/auth/logout", { method: "POST" });
    } finally {
      realtime.stop();
      setUser(null);
      window.location.href = "/login";
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Pick up changes the Boss made (work roles, permissions) when the person comes back to the app,
  // without logging out. Silent: a network hiccup never logs anyone out, and nothing re-renders unless
  // something actually changed.
  useEffect(() => {
    let last = Date.now();
    const check = async () => {
      if (document.visibilityState !== "visible" || Date.now() - last < 30_000) return;
      last = Date.now();
      try {
        const me = await api<User>("/auth/me");
        setUser((prev) => (prev && JSON.stringify(prev) === JSON.stringify(me) ? prev : me));
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) setUser(null);
      }
    };
    const onVisible = () => void check();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onVisible);
    const t = window.setInterval(() => { if (document.visibilityState === "visible") onVisible(); }, 5 * 60_000); // v2.119
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", onVisible);
      window.clearInterval(t);
    };
  }, []);

  return <AuthContext.Provider value={{ user, loading, refresh, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/**
 * Client-side route guard. This is for user experience only — every API endpoint
 * enforces the same rules on the server, so hiding a page is never the only protection.
 */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  const allowed = !!user && !user.must_change_password && user.role === role;

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (!allowed) router.replace(homeFor(user));
  }, [loading, user, allowed, router, pathname]);

  if (loading || !allowed) return <Spinner />;
  return <>{children}</>;
}
