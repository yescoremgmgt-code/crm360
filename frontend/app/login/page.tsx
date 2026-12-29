"use client";

import { Eye, EyeOff, ShieldCheck, Smartphone } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";

import { homeFor, useAuth } from "@/components/AuthProvider";
import { Alert, Button, Field, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { LoginResponse } from "@/types";

/** Only allow redirects to paths inside this app (blocks open-redirects). */
function safeNext(next: string | null, role: "admin" | "employee"): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return null;
  if (next === "/app-login") return next; // v2.104: one-click login for the Windows app
  // The Claude connection sign-in page (boss only) is also allowed for the admin.
  if (role === "admin" && next.startsWith("/oauth/authorize?")) return next;
  if (role === "admin" && !next.startsWith("/admin")) return null;
  if (role === "employee" && !next.startsWith("/employee")) return null;
  return next;
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { user, loading, refresh } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!loading && user) router.replace(homeFor(user));
  }, [loading, user, router]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api<LoginResponse>("/auth/login", {
        method: "POST",
        body: { username, password },
      });
      await refresh();
      const dest = res.must_change_password
        ? "/change-password"
        : safeNext(params.get("next"), res.user.role) ?? homeFor(res.user);
      // /oauth/* is served by the backend, not by a page in this app: do a full navigation.
      if (dest.startsWith("/oauth/") || dest === "/app-login") window.location.assign(dest);
      else router.replace(dest);
    } catch (err) {
      setError(errorMessage(err));
      setPassword("");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {params.get("expired") && !error && (
        <Alert tone="amber">Your session ended. Please log in again.</Alert>
      )}
      {error && <Alert>{error}</Alert>}
      <Field
        label="Username"
        name="username"
        autoComplete="username"
        autoCapitalize="none"
        spellCheck={false}
        value={username}
        onChange={(e) => setUsername(e.target.value)}
        required
        autoFocus
      />
      <div className="relative">
        <Field
          label="Password"
          name="password"
          type={showPassword ? "text" : "password"}
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <button
          type="button"
          onClick={() => setShowPassword((s) => !s)}
          className="absolute right-2.5 top-[34px] rounded p-1 text-slate-400 hover:text-slate-600"
          aria-label={showPassword ? "Hide password" : "Show password"}
        >
          {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      <Button type="submit" className="w-full py-2.5" loading={submitting} disabled={!username || !password}>
        Log in
      </Button>
      <p className="text-center text-xs text-slate-500">
        Forgot your password? Ask the admin to reset it.
      </p>
      <p className="text-center text-sm">
        <a href="/install" className="inline-flex items-center gap-1.5 font-medium text-navy-700 hover:underline">
          <Smartphone className="h-4 w-4" aria-hidden /> Install the app on your phone
        </a>
      </p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-navy-950 p-12 text-white lg:flex">
        <div>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/logo-square.png" alt="Yes Print — Always Yes" width={96} height={96} className="mb-5 h-24 w-24 rounded-2xl shadow-lg" />
          <div className="text-2xl font-semibold tracking-tight">Yes Print CRM 360</div>
          <div className="mt-1 text-sm text-navy-200">Company Management &amp; Task Accountability System</div>
        </div>
        <div className="max-w-md">
          <p className="text-3xl font-semibold leading-tight">
            Every task, every update, every conversation — in one accountable place.
          </p>
          <p className="mt-4 text-sm text-navy-200">
            Assign work, track progress, review results and keep a permanent record of who did what.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-navy-300">
          <ShieldCheck className="h-4 w-4" aria-hidden /> Internal system · authorised staff only
        </div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/logo-square.png" alt="Yes Print — Always Yes" width={72} height={72} className="mb-4 h-[72px] w-[72px] rounded-2xl shadow" />
            <div className="text-2xl font-semibold tracking-tight text-navy-900">Yes Print CRM 360</div>
            <div className="mt-1 text-sm text-slate-500">Company Management &amp; Task Accountability System</div>
          </div>
          <h1 className="text-xl font-semibold text-slate-900">Log in to your account</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500">Use the username given to you by the admin.</p>
          <Suspense fallback={<Spinner />}>
            <LoginForm />
          </Suspense>
        </div>
      </div>
    </div>
  );
}
