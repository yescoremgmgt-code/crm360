"use client";

import { useParams } from "next/navigation";

import { MarketingClient } from "@/components/marketing/Marketing";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <MarketingClient key={id} id={Number(id)} role="employee" />;
}
