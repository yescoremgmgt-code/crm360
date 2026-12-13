"use client";

import { useParams } from "next/navigation";

import { TaskDetail } from "@/components/TaskDetail";
import { Alert } from "@/components/ui";

export default function AdminTaskPage() {
  const { id } = useParams<{ id: string }>();
  const taskId = Number(id);
  if (!Number.isInteger(taskId) || taskId <= 0) return <Alert>Invalid task link.</Alert>;
  return <TaskDetail taskId={taskId} role="admin" />;
}
