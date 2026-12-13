"use client";

import { useParams } from "next/navigation";

import { GroupChat } from "@/components/GroupChats";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return <GroupChat key={id} id={Number(id)} role="employee" />;
}
