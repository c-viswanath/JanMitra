import { AlertTriangle, ArrowUpRight, CheckCircle2, Clock } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state/empty-state";
import { Shell } from "@/components/layout/shell";
import { Skeleton } from "@/components/skeleton/skeleton";
import { IDPill } from "@/components/status/id-pill";
import { StatusBadge } from "@/components/status/status-badge";
import { getAuthedJson } from "@/lib/api/client";
import { type ConversationSummary, listConversations } from "@/lib/api/conversations";
import { getOfficerSummary, listGrievances } from "@/lib/api/grievances";
import { requireOfficer } from "@/lib/auth/middleware";
import { formatRelativeTime } from "@/lib/utils/format";
import { format } from "date-fns";

// ---------------------------------------------------------------------------
// Types for aggregate stats
// ---------------------------------------------------------------------------
// Matches the v_sla_breaches view shape returned by GET /sla/breaches.
interface SLABreach {
  grievance_id: string;
  tracking_no: string;
  citizen_id: string;
  department_id: string;
  status: string;
  sla_resolution_by: string | null;
  hours_overdue: number | null;
}

// ---------------------------------------------------------------------------
// Greeting
// ---------------------------------------------------------------------------
function getGreeting(name: string | null | undefined): string {
  const h = new Date().getHours();
  const timeOfDay = h < 12 ? "morning" : h < 17 ? "afternoon" : "evening";
  return `Good ${timeOfDay}, ${name ?? "Officer"}`;
}

// ---------------------------------------------------------------------------
// Stat card — no charts, just number + label + delta
// ---------------------------------------------------------------------------
interface StatCardProps {
  label: string;
  value: number;
  delta_24h: number;
  tone?: "default" | "warn" | "error";
}

function StatCard({ label, value, delta_24h, tone = "default" }: StatCardProps) {
  const valueColor =
    tone === "error"
      ? "text-status-error"
      : tone === "warn"
        ? "text-status-warn"
        : "text-text-primary";

  const deltaColor =
    delta_24h > 0 ? "text-status-warn" : delta_24h < 0 ? "text-status-ok" : "text-text-muted";

  return (
    <div className="rounded-md border border-border bg-bg-surface p-4 space-y-3">
      <p className="text-h3 text-text-secondary">{label}</p>
      <p className={`text-h1 tabular-nums ${valueColor}`}>{value.toLocaleString("en-IN")}</p>
      {delta_24h === 0 ? (
        <p className="text-small text-text-muted">— no change</p>
      ) : (
        <p className={`text-small ${deltaColor}`}>
          {delta_24h > 0 ? "↑" : "↓"} {Math.abs(delta_24h)} from yesterday
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Channel badge
// ---------------------------------------------------------------------------
function channelTone(channel: string): "ok" | "warn" | "error" | "info" | "neutral" {
  switch (channel) {
    case "voice":
      return "info";
    case "whatsapp":
      return "ok";
    case "sms":
      return "warn";
    default:
      return "neutral";
  }
}

// ---------------------------------------------------------------------------
// SLA label helper
// ---------------------------------------------------------------------------
function slaLabel(deadlineStr: string | null): {
  text: string;
  color: string;
} {
  if (!deadlineStr) return { text: "No SLA", color: "text-text-muted" };
  const deadline = new Date(deadlineStr);
  const remainingMs = deadline.getTime() - Date.now();
  if (remainingMs < 0) {
    const hoursOver = Math.round(Math.abs(remainingMs) / 3600000);
    return {
      text: `Breached ${hoursOver}h ago`,
      color: "text-status-error",
    };
  }
  const hoursLeft = Math.round(remainingMs / 3600000);
  const color = hoursLeft < 8 ? "text-status-warn" : "text-status-ok";
  return { text: `${hoursLeft}h to SLA`, color };
}

// ---------------------------------------------------------------------------
// Data-fetching components (wrapped in Suspense)
// ---------------------------------------------------------------------------
async function StatsSection({ token, officerId }: { token: string; officerId?: string | null }) {
  // Fetch live deltas from GET /stats/officer-summary
  let summary: Awaited<ReturnType<typeof getOfficerSummary>> | null = null;
  try {
    summary = await getOfficerSummary(token, officerId);
  } catch {
    // service may be offline in dev
  }

  const awaitingReply = summary?.awaiting_reply.current ?? 0;
  const awaitingDelta = summary?.awaiting_reply.delta_24h ?? 0;
  const slaBreachCount = summary?.sla_breaches.current ?? 0;
  const slaDelta = summary?.sla_breaches.delta_24h ?? 0;
  const filedToday = summary?.filed_today.current ?? 0;
  const filedDelta = summary?.filed_today.delta_24h ?? 0;

  return (
    <div className="grid grid-cols-3 gap-4">
      <StatCard
        label="Awaiting Reply"
        value={awaitingReply}
        delta_24h={awaitingDelta}
        tone="default"
      />
      <StatCard
        label="SLA Breaches"
        value={slaBreachCount}
        delta_24h={slaDelta}
        tone={slaBreachCount > 0 ? "error" : "default"}
      />
      <StatCard label="Filed Today" value={filedToday} delta_24h={filedDelta} tone="default" />
    </div>
  );
}

function StatsSkeleton() {
  return (
    <div className="grid grid-cols-3 gap-4">
      {[1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-28 rounded-md" />
      ))}
    </div>
  );
}

async function RecentConversationsSection({ token }: { token: string }) {
  let conversations: ConversationSummary[] = [];
  try {
    const resp = await listConversations({ limit: 4 }, token);
    conversations = resp.items;
  } catch {
    // service may be offline
  }

  return (
    <section aria-labelledby="recent-convs-heading">
      <div className="flex items-center justify-between mb-3">
        <h2 id="recent-convs-heading" className="text-h3 text-text-secondary">
          Recent Conversations
        </h2>
        <Link
          href="/conversations"
          className="text-small text-text-muted hover:text-text-secondary transition-colors duration-[80ms] flex items-center gap-1"
        >
          View all <ArrowUpRight size={12} aria-hidden />
        </Link>
      </div>

      <div className="rounded-md border border-border overflow-hidden">
        {conversations.length === 0 ? (
          <EmptyState
            icon={Clock}
            title="No conversations yet"
            description="When citizens call in, conversations will appear here."
          />
        ) : (
          <table className="w-full text-small" aria-label="Recent conversations">
            <thead>
              <tr className="border-b border-border bg-bg-elevated">
                <th className="px-3 py-2 text-left text-text-muted font-medium">Time</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Channel</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Citizen</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Status</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Outcome</th>
              </tr>
            </thead>
            <tbody>
              {conversations.map((conv) => (
                <tr
                  key={conv.conversation_id}
                  className="border-b border-border-soft last:border-0 hover:bg-bg-surface transition-colors duration-[80ms]"
                >
                  <td className="px-3 py-2 text-text-muted font-mono text-[12px]">
                    {formatRelativeTime(conv.started_at)}
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge tone={channelTone(conv.channel)}>{conv.channel}</StatusBadge>
                    {conv.language_detected && (
                      <span className="ml-1.5 text-text-muted text-nano">
                        {conv.language_detected}
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-text-primary">
                    {/* citizen_name is PII — server component cannot use ConsentGate;
                        render IDPill only; name reveal is available in the drawer */}
                    <IDPill id={conv.citizen_id ?? conv.conversation_id} />
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge
                      tone={
                        conv.outcome === "ended" || conv.outcome === "filed"
                          ? "ok"
                          : conv.outcome === "blocked"
                            ? "error"
                            : conv.outcome === "open"
                              ? "info"
                              : "warn"
                      }
                    >
                      {conv.outcome}
                    </StatusBadge>
                  </td>
                  <td className="px-3 py-2 text-text-muted font-mono text-[12px]">
                    <span className="text-text-muted">—</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function TableSkeleton() {
  return <Skeleton className="h-48 rounded-md" />;
}

async function AttentionGrievancesSection({ token }: { token: string }) {
  let breaches: SLABreach[] = [];
  try {
    breaches = await getAuthedJson<SLABreach[]>("grievance", "/sla/breaches?limit=3", token);
  } catch {
    // offline in dev
  }

  // Also get open grievances
  let openGrievances: Awaited<ReturnType<typeof listGrievances>> = [];
  try {
    openGrievances = await listGrievances({ status: "open", limit: 3 }, token);
  } catch {
    // offline
  }

  const breachIds = new Set(breaches.map((b) => b.grievance_id));
  const attentionGrievances = [
    ...breaches.map((b) => ({
      grievance_id: b.grievance_id,
      tracking_no: b.tracking_no,
      category: b.department_id ?? "UNKNOWN",
      // v_sla_breaches has no filed_at; show the SLA deadline instead.
      filed_at: null as string | null,
      sla_deadline: b.sla_resolution_by,
      status: b.status,
      isBreach: true,
    })),
    ...openGrievances
      .filter((g) => !breachIds.has(g.grievance_id))
      .slice(0, Math.max(0, 3 - breaches.length))
      .map((g) => ({
        grievance_id: g.grievance_id,
        tracking_no: g.tracking_no,
        category: g.category_id ?? "UNKNOWN",
        filed_at: g.filed_at,
        sla_deadline: null,
        status: g.status,
        isBreach: false,
      })),
  ].slice(0, 3);

  return (
    <section aria-labelledby="attention-heading">
      <div className="flex items-center justify-between mb-3">
        <h2 id="attention-heading" className="text-h3 text-text-secondary">
          Grievances Needing Attention
        </h2>
        <Link
          href="/grievances"
          className="text-small text-text-muted hover:text-text-secondary transition-colors duration-[80ms] flex items-center gap-1"
        >
          View all <ArrowUpRight size={12} aria-hidden />
        </Link>
      </div>

      <div className="rounded-md border border-border overflow-hidden">
        {attentionGrievances.length === 0 ? (
          <EmptyState
            icon={CheckCircle2}
            title="No grievances need attention"
            description="All grievances are on track. New ones will appear here."
          />
        ) : (
          <table className="w-full text-small" aria-label="Grievances needing attention">
            <thead>
              <tr className="border-b border-border bg-bg-elevated">
                <th className="px-3 py-2 text-left text-text-muted font-medium">Tracking</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Category</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Filed</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">SLA</th>
              </tr>
            </thead>
            <tbody>
              {attentionGrievances.map((g) => {
                const { text: slaText, color: slaColor } = slaLabel(g.sla_deadline);
                return (
                  <tr
                    key={g.grievance_id}
                    className="border-b border-border-soft last:border-0 hover:bg-bg-surface transition-colors duration-[80ms]"
                  >
                    <td className="px-3 py-2">
                      <span className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm">
                        {g.tracking_no}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-text-secondary">{g.category}</td>
                    <td className="px-3 py-2 text-text-muted font-mono text-[12px]">
                      {formatRelativeTime(g.filed_at)}
                    </td>
                    <td className={`px-3 py-2 font-mono text-[12px] ${slaColor}`}>
                      {g.isBreach && (
                        <AlertTriangle
                          size={12}
                          className="inline mr-1 text-status-error"
                          aria-hidden
                        />
                      )}
                      {slaText}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------
export default async function HomePage() {
  const officer = await requireOfficer();
  const token = officer.accessToken;

  const today = format(new Date(), "EEEE, d MMMM yyyy");

  return (
    <Shell>
      {/* Greeting */}
      <div className="mb-6">
        <h1 className="text-h1 text-text-primary">{getGreeting(officer.name)}</h1>
        <p className="text-small text-text-muted mt-1">{today}</p>
      </div>

      {/* Stat cards */}
      <div className="mb-8">
        <Suspense fallback={<StatsSkeleton />}>
          <StatsSection token={token} officerId={officer.id} />
        </Suspense>
      </div>

      {/* Recent conversations */}
      <div className="mb-8">
        <Suspense fallback={<TableSkeleton />}>
          <RecentConversationsSection token={token} />
        </Suspense>
      </div>

      {/* Attention grievances */}
      <Suspense fallback={<TableSkeleton />}>
        <AttentionGrievancesSection token={token} />
      </Suspense>
    </Shell>
  );
}
