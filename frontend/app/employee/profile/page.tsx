"use client";

import { KeyRound } from "lucide-react";
import Link from "next/link";

import { AppearanceCard } from "@/components/AppearanceCard";
import { useAuth } from "@/components/AuthProvider";
import { DesktopAlertsCard } from "@/components/DesktopAlertsCard";
import { PushCard } from "@/components/PushCard";
import { SessionsCard } from "@/components/SessionsCard";
import { Avatar, Card, PageHeader } from "@/components/ui";
import { formatDateTime } from "@/lib/format";

export default function ProfilePage() {
  const { user } = useAuth();
  if (!user) return null;

  const rows: [string, string][] = [
    ["Full name", user.full_name],
    ["Username", user.username],
    ["Designation", user.designation ?? "—"],
    ["Department", user.department?.name ?? "—"],
    ["Email", user.email ?? "—"],
    ["Phone", user.phone ?? "—"],
    ["Last login", formatDateTime(user.last_login_at)],
  ];

  return (
    <>
      <PageHeader title="My Profile" subtitle="Contact the admin to change your details" />
      <Card className="max-w-2xl p-6">
        <div className="mb-6 flex items-center gap-4">
          <Avatar name={user.full_name} color={user.avatar_color} size="lg" />
          <div>
            <div className="text-lg font-semibold text-slate-900">{user.full_name}</div>
            <div className="text-sm text-slate-500">{user.designation}</div>
          </div>
        </div>
        <dl className="divide-y divide-slate-100 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="grid grid-cols-3 gap-4 py-2.5">
              <dt className="text-slate-500">{k}</dt>
              <dd className="col-span-2 text-slate-900">{v}</dd>
            </div>
          ))}
        </dl>
        <Link
          href="/change-password"
          className="mt-6 inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <KeyRound className="h-4 w-4" aria-hidden /> Change password
        </Link>
      </Card>
      <div className="mt-5 grid max-w-2xl gap-5">
        <PushCard />
        <DesktopAlertsCard />
        <AppearanceCard />
        <SessionsCard />
      </div>
    </>
  );
}
