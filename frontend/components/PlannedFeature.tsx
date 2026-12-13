"use client";

import { Construction } from "lucide-react";
import { usePathname } from "next/navigation";

import { Card, PageHeader } from "@/components/ui";
import { findNavItem, PHASE_NAMES, type NavItem } from "@/lib/nav";

/** Honest placeholder for a module that has not been built yet. */
export function PlannedFeature({ nav }: { nav: NavItem[] }) {
  const pathname = usePathname();
  const item = findNavItem(nav, pathname);
  const phase = item?.phase;

  return (
    <>
      <PageHeader title={item?.label ?? "Page not found"} />
      <Card className="flex flex-col items-center px-6 py-14 text-center">
        <Construction className="h-10 w-10 text-navy-300" aria-hidden />
        {phase ? (
          <>
            <h2 className="mt-4 text-base font-semibold text-slate-900">Not built yet</h2>
            <p className="mt-1 max-w-md text-sm text-slate-500">
              This module is scheduled for <strong>{PHASE_NAMES[phase]}</strong>. It is intentionally
              left empty rather than showing sample data.
            </p>
          </>
        ) : (
          <>
            <h2 className="mt-4 text-base font-semibold text-slate-900">Page not found</h2>
            <p className="mt-1 text-sm text-slate-500">Use the sidebar to choose a section.</p>
          </>
        )}
      </Card>
    </>
  );
}
