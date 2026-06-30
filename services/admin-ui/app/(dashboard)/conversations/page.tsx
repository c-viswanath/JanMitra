import { ConversationsClient } from "@/components/conversation/conversations-client";
import { listConversations } from "@/lib/api/conversations";
import { auth } from "@/lib/auth/auth";
import { redirect } from "next/navigation";

interface SearchParams {
  period?: string;
  channel?: string;
  language?: string;
  filed?: string;
  offset?: string;
}

interface PageProps {
  searchParams: Promise<SearchParams>;
}

export const metadata = { title: "Conversations — JanMitra" };

export default async function ConversationsPage({ searchParams }: PageProps) {
  const session = await auth();
  if (!session?.user || !("accessToken" in session)) redirect("/login");
  const token = (session as typeof session & { accessToken?: string }).accessToken ?? "";

  const sp = await searchParams;

  // Map period filter to date range
  const channel = sp.channel ?? "";
  const language = sp.language ?? "";

  const conversations = await listConversations(
    {
      channel: channel || undefined,
      language: language || undefined,
      limit: 100,
      offset: sp.offset ? Number(sp.offset) : 0,
    },
    token
  )
    .then((r) => r.items)
    .catch(() => []);

  return (
    <div className="flex flex-col gap-6 px-8 py-6 max-w-[1400px] mx-auto">
      {/* Page title */}
      <h1 className="text-h1 text-text-primary">Conversations</h1>

      {/* Client component handles filters + table + drawer */}
      <ConversationsClient
        initialData={conversations}
        initialFilters={{
          period: sp.period ?? "today",
          channel: sp.channel ?? "",
          language: sp.language ?? "",
          filed: sp.filed ?? "",
        }}
      />
    </div>
  );
}
