"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ConversationList } from "@/components/ConversationList";
import { cx, PageHeader, Spinner } from "@/components/ui";

function Inner() {
  const params = useSearchParams();
  const [awaiting, setAwaiting] = useState(params.get("awaiting") === "1");
  return (
    <>
      <PageHeader title="Conversations" subtitle="Every task conversation across the team, newest first" />
      <div className="mb-4 inline-flex rounded-lg border border-slate-200 bg-white p-0.5 text-sm">
        {[
          { v: false, label: "All" },
          { v: true, label: "Awaiting my reply" },
        ].map((o) => (
          <button
            key={o.label}
            onClick={() => setAwaiting(o.v)}
            className={cx("rounded-md px-3 py-1.5", awaiting === o.v ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-50")}
          >
            {o.label}
          </button>
        ))}
      </div>
      <ConversationList key={String(awaiting)} role="admin" awaitingOnly={awaiting} />
    </>
  );
}

export default function AdminConversationsPage() {
  return (
    <Suspense fallback={<Spinner />}>
      <Inner />
    </Suspense>
  );
}
