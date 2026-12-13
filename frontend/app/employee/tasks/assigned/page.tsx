"use client";

import { useAuth } from "@/components/AuthProvider";
import { TaskList } from "@/components/TaskList";
import { Alert, PageHeader } from "@/components/ui";

const PRESET = { sort: "due_date", order: "asc" as const };

export default function AssignedByMePage() {
  const { user } = useAuth();
  const allowed = (user?.assign_scope ?? "none") !== "none";
  return (
    <>
      <PageHeader
        title="Assigned by me"
        subtitle="Tasks you gave to others. You approve the work first, then the Boss gives the final approval."
      />
      {!allowed && (
        <div className="mb-4">
          <Alert tone="amber">
            You can&apos;t assign new tasks right now. The Boss decides who can assign tasks. Tasks you assigned earlier stay here.
          </Alert>
        </div>
      )}
      <TaskList role="employee" preset={PRESET} allowCreate assignedByMe />
    </>
  );
}
