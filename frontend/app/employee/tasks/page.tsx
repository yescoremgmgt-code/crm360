"use client";

import { TaskList } from "@/components/TaskList";
import { PageHeader } from "@/components/ui";

const PRESET = { sort: "due_date", order: "asc" as const };

export default function MyTasksPage() {
  return (
    <>
      <PageHeader title="My Tasks" subtitle="Everything assigned to you, soonest deadline first. Use “Add my task” for work you plan yourself." />
      <TaskList role="employee" preset={PRESET} allowCreate />
    </>
  );
}
