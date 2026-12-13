"use client";

import { TaskList } from "@/components/TaskList";
import { PageHeader } from "@/components/ui";

export default function AllTasksPage() {
  return (
    <>
      <PageHeader title="All Tasks" subtitle="Every task across the team — search, filter and sort" />
      <TaskList role="admin" allowCreate />
    </>
  );
}
