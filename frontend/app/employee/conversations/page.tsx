"use client";

import { ConversationList } from "@/components/ConversationList";
import { PageHeader } from "@/components/ui";

export default function MyConversationsPage() {
  return (
    <>
      <PageHeader title="My Conversations" subtitle="Messages on your tasks, newest first" />
      <ConversationList role="employee" />
    </>
  );
}
