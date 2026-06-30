import { getServiceUrl } from "@/lib/api/client";
import { auth } from "@/lib/auth/auth";
import { type NextRequest, NextResponse } from "next/server";

/**
 * Command palette search endpoint.
 * Fans out to multiple backend services and merges results.
 */
export async function GET(req: NextRequest) {
  const session = await auth();
  const s = session as typeof session & { accessToken?: string };
  const token = s?.accessToken;

  const q = req.nextUrl.searchParams.get("q") ?? "";
  if (!q.trim()) {
    return NextResponse.json({ results: [] });
  }

  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };

  type SearchResult = {
    id: string;
    type: "conversation" | "grievance" | "citizen" | "scheme";
    label: string;
    meta?: string;
    href: string;
  };

  const results: SearchResult[] = [];

  // Fan out in parallel — best-effort; partial failures don't block
  await Promise.allSettled([
    // Grievances by tracking number prefix
    fetch(
      `${getServiceUrl("grievance")}/grievances?tracking_prefix=${encodeURIComponent(q)}&limit=5`,
      { headers }
    ).then(async (r) => {
      if (!r.ok) return;
      const data = (await r.json()) as Array<{
        grievance_id: string;
        tracking_no: string;
        title: string | null;
        status: string;
      }>;
      for (const g of data) {
        results.push({
          id: g.grievance_id,
          type: "grievance",
          label: g.tracking_no + (g.title ? ` — ${g.title}` : ""),
          meta: g.status,
          href: `/grievances?id=${g.grievance_id}`,
        });
      }
    }),

    // Conversations by ID prefix
    fetch(
      `${getServiceUrl("orchestrator")}/conversations?id_prefix=${encodeURIComponent(q)}&limit=5`,
      { headers }
    ).then(async (r) => {
      if (!r.ok) return;
      const data = (await r.json()) as Array<{
        conversation_id: string;
        citizen_name: string | null;
        channel: string;
      }>;
      for (const c of data) {
        results.push({
          id: c.conversation_id,
          type: "conversation",
          label: c.citizen_name ?? `${c.conversation_id.slice(0, 12)}…`,
          meta: c.channel,
          href: `/conversations?id=${c.conversation_id}`,
        });
      }
    }),
  ]);

  return NextResponse.json({ results: results.slice(0, 10) });
}
