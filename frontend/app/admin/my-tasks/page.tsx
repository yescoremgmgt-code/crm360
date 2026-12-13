"use client";

import { useAuth } from "@/components/AuthProvider";
import { TaskList } from "@/components/TaskList";
import { PageHeader, Spinner } from "@/components/ui";

const PRESET = { sort: "due_date", order: "asc" as const };

/** The Boss's own tasks: ones he added for himself, or where he works alongside the team. */
export default function BossMyTasksPage() {
  const { user } = useAuth();
  if (!user) return <Spinner />;
  return (
    <>
      <PageHeader
        title="My Tasks"
        subtitle="Your own tasks. Only you can see the ones that are just for you. Mark them Completed yourself, no approval needed."
      />
      <TaskList role="admin" fixedAssigneeId={user.id} preset={PRESET} allowCreate />
    </>
  );
}
