"use client";

import { KeyRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { homeFor, useAuth } from "@/components/AuthProvider";
import { Alert, Button, Card, Field, Spinner } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import type { User } from "@/types";

export default function ChangePasswordPage() {
  const router = useRouter();
  const { user, loading, refresh, logout } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<{ field?: string | null; message: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login?next=/change-password");
  }, [loading, user, router]);

  if (loading || !user) return <Spinner />;

  const forced = user.must_change_password;
  const mismatch = confirm.length > 0 && confirm !== next;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (next !== confirm) return;
    setError(null);
    setSaving(true);
    try {
      await api<User>("/auth/change-password", {
        method: "POST",
        body: { current_password: current, new_password: next },
      });
      const fresh = await refresh();
      setDone(true);
      setTimeout(() => router.replace(fresh ? homeFor(fresh) : "/login"), 900);
    } catch (err) {
      setError({ field: err instanceof ApiError ? err.field : null, message: errorMessage(err) });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-12">
      <Card className="w-full max-w-md p-6 sm:p-8">
        <div className="mb-6 flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-navy-50 text-navy-700">
            <KeyRound className="h-5 w-5" aria-hidden />
          </span>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              {forced ? "Set your own password" : "Change password"}
            </h1>
            <p className="text-sm text-slate-500">
              {forced
                ? "You are using a temporary password. Choose a new one to continue."
                : "Other devices will be signed out."}
            </p>
          </div>
        </div>

        {done ? (
          <Alert tone="green">Password updated. Taking you to your dashboard…</Alert>
        ) : (
          <form onSubmit={onSubmit} className="space-y-4">
            {error && !error.field && <Alert>{error.message}</Alert>}
            <Field
              label={forced ? "Temporary password" : "Current password"}
              name="current_password"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              error={error?.field === "current_password" ? error.message : null}
              required
            />
            <Field
              label="New password"
              name="new_password"
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
              hint="At least 10 characters, with letters and numbers."
              error={error?.field === "new_password" ? error.message : null}
              required
            />
            <Field
              label="Confirm new password"
              name="confirm_password"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              error={mismatch ? "Passwords do not match" : null}
              required
            />
            <div className="flex items-center justify-between pt-2">
              {forced ? (
                <Button type="button" variant="ghost" onClick={() => void logout()}>
                  Log out
                </Button>
              ) : (
                <Button type="button" variant="ghost" onClick={() => router.back()}>
                  Cancel
                </Button>
              )}
              <Button type="submit" loading={saving} disabled={!current || !next || mismatch}>
                Save password
              </Button>
            </div>
          </form>
        )}
      </Card>
    </div>
  );
}
