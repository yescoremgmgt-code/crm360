"use client";

import { useParams } from "next/navigation";

import { TaskList } from "@/components/TaskList";
import { Alert, PageHeader } from "@/components/ui";
import { STATUS_META, statusFromSlug } from "@/lib/taskMeta";

const PRESET = { sort: "due_date", order: "asc" as const };

export default function TasksByStatusPage() {
  const { status: slug } = useParams<{ status: string }>();
  const status = statusFromSlug(slug);
  if (!status) return <Alert>Unknown task status.</Alert>;
  return (
    <>
      <PageHeader title={STATUS_META[status].label} subtitle="Your tasks with this status" />
      <TaskList key={status} role="employee" fixedStatus={status} preset={PRESET} />
    </>
  );
}
