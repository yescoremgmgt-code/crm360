"use client";

import type { ReactNode } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireRole } from "@/components/AuthProvider";
import { ADMIN_NAV } from "@/lib/nav";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <RequireRole role="admin">
      <AppShell nav={ADMIN_NAV}>{children}</AppShell>
    </RequireRole>
  );
}
