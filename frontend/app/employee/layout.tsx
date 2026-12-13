"use client";

import type { ReactNode } from "react";

import { AppShell } from "@/components/AppShell";
import { RequireRole } from "@/components/AuthProvider";
import { EMPLOYEE_NAV } from "@/lib/nav";

export default function EmployeeLayout({ children }: { children: ReactNode }) {
  return (
    <RequireRole role="employee">
      <AppShell nav={EMPLOYEE_NAV}>{children}</AppShell>
    </RequireRole>
  );
}
