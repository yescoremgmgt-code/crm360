"use client";

import { useParams } from "next/navigation";

import { VideoJobView } from "@/components/VideoJobs";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <VideoJobView key={id} id={Number(id)} role="employee" kind="graphic" />;
}
