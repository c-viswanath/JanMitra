import { ConversationDrawer } from "@/components/conversation/conversation-drawer";
import { getConversation } from "@/lib/api/conversations";
import { auth } from "@/lib/auth/auth";
import { redirect } from "next/navigation";

interface PageProps {
  params: Promise<{ id: string }>;
}

export default async function ConversationDetailPage({ params }: PageProps) {
  const session = await auth();
  if (!session?.user || !("accessToken" in session)) redirect("/login");
  const token = (session as typeof session & { accessToken?: string }).accessToken ?? "";

  const { id } = await params;

  const conversation = await getConversation(id, token).catch(() => null);

  if (!conversation) {
    return (
      <div className="flex flex-col gap-6 px-8 py-6 max-w-[1400px] mx-auto">
        <p className="text-small text-text-secondary">Conversation not found.</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 px-8 py-6 max-w-[1400px] mx-auto">
      <ConversationDrawer conversation={conversation} inline />
    </div>
  );
}
