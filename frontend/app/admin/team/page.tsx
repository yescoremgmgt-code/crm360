"use client";

import { TeamGrid } from "@/components/TeamGrid";
import { Alert, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { boardsService } from "@/services/boards";
import { tasksService } from "@/services/tasks";

export default function TeamPage() {
  const { data, loading, error } = useAsync(() => tasksService.adminDashboard());
  const orders = useAsync(() => boardsService.salespersonStats().catch(() => ({})));
  return (
    <>
      <PageHeader title="Team Members" subtitle="Open a member to see their tasks, profile and activity" />
      {error && <Alert>{error}</Alert>}
      {loading ? <Spinner /> : data && <TeamGrid members={data.team} orders={orders.data} />}
    </>
  );
}
