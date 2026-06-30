import { format, subDays } from "date-fns";
import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state/empty-state";
import { Shell } from "@/components/layout/shell";
import { Skeleton } from "@/components/skeleton/skeleton";
import { getAuthedJson } from "@/lib/api/client";
import { listGrievances } from "@/lib/api/grievances";
import { requireOfficer } from "@/lib/auth/middleware";
import { BreachRateChart, DeptBreachChart } from "./charts";
import type { BreachRateDatum, DeptBreachDatum } from "./charts";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------
interface SLABreach {
  grievance_id: string;
  tracking_no: string;
  department_id: string | null;
  citizen_id: string | null;
  status: string;
  sla_resolution_by: string | null;
  hours_overdue: number | null;
}

// ---------------------------------------------------------------------------
// Stat card (identical pattern to /home but 4 cards here)
// ---------------------------------------------------------------------------
interface StatCardProps {
  label: string;
  value: number;
  tone?: "default" | "warn" | "error" | "ok";
}

function StatCard({ label, value, tone = "default" }: StatCardProps) {
  const valueColor =
    tone === "error"
      ? "text-status-error"
      : tone === "warn"
        ? "text-status-warn"
        : tone === "ok"
          ? "text-status-ok"
          : "text-text-primary";

  return (
    <div className="rounded-md border border-border bg-bg-surface p-4 space-y-2">
      <p className="text-h3 text-text-secondary">{label}</p>
      <p className={`text-h1 tabular-nums ${valueColor}`}>{value.toLocaleString("en-IN")}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Aggregate helpers
// ---------------------------------------------------------------------------
function buildDeptBreachData(breaches: SLABreach[]): DeptBreachDatum[] {
  const counts: Record<string, number> = {};
  for (const b of breaches) {
    const dept = b.department_id ?? "UNKNOWN";
    counts[dept] = (counts[dept] ?? 0) + 1;
  }
  return Object.entries(counts)
    .sort(([, a], [, b]) => b - a)
    .map(([department, count]) => ({ department, count }));
}

function buildBreachRateData(breaches: SLABreach[]): BreachRateDatum[] {
  // Last 14 days, count breaches filed per day
  const today = new Date();
  const days: BreachRateDatum[] = [];
  for (let i = 13; i >= 0; i--) {
    const d = subDays(today, i);
    const label = format(d, "MMM d");
    const dayStr = format(d, "yyyy-MM-dd");
    // v_sla_breaches exposes sla_resolution_by (not filed_at); bucket by the
    // breach deadline day. Guard against missing/short values defensively.
    const count = breaches.filter((b) => (b.sla_resolution_by ?? "").startsWith(dayStr)).length;
    days.push({ date: label, breaches: count });
  }
  return days;
}

// ---------------------------------------------------------------------------
// Data sections
// ---------------------------------------------------------------------------
async function SLAStatsSection({ token }: { token: string }) {
  const [openResult, breachResult, resolvedResult] = await Promise.allSettled([
    listGrievances(
      { status: "open,acknowledged,in_progress,escalated,reopened", limit: 200 },
      token
    ),
    getAuthedJson<SLABreach[]>("grievance", "/sla/breaches?limit=100", token),
    listGrievances({ status: "resolved", limit: 200 }, token),
  ]);

  const openGrievances = openResult.status === "fulfilled" ? openResult.value : [];
  const breaches = breachResult.status === "fulfilled" ? breachResult.value : [];
  const resolved = resolvedResult.status === "fulfilled" ? resolvedResult.value : [];

  const todayStr = new Date().toISOString().slice(0, 10);
  const sevenDaysAgo = subDays(new Date(), 7).toISOString();
  const dueToday = openGrievances.filter((g) =>
    // Approximate: filed + expected window; we use filed_at as a proxy.
    (g.filed_at ?? "").startsWith(todayStr)
  ).length;
  const resolved7d = resolved.filter((g) => g.resolved_at && g.resolved_at >= sevenDaysAgo).length;

  return (
    <div className="grid grid-cols-4 gap-4">
      <StatCard label="Open" value={openGrievances.length} />
      <StatCard
        label="Breached"
        value={breaches.length}
        tone={breaches.length > 0 ? "error" : "default"}
      />
      <StatCard label="Due Today" value={dueToday} tone={dueToday > 5 ? "warn" : "default"} />
      <StatCard label="Resolved 7d" value={resolved7d} tone="ok" />
    </div>
  );
}

async function SLAChartsSection({ token }: { token: string }) {
  let breaches: SLABreach[] = [];
  try {
    breaches = await getAuthedJson<SLABreach[]>("grievance", "/sla/breaches?limit=100", token);
  } catch {
    // offline
  }

  const deptData = buildDeptBreachData(breaches);
  const trendData = buildBreachRateData(breaches);

  return (
    <div className="space-y-6">
      {/* Breaches by department */}
      <section aria-labelledby="dept-chart-heading">
        <h2 id="dept-chart-heading" className="text-h3 text-text-secondary mb-3">
          Breaches by Department (last 14 days)
        </h2>
        <div className="rounded-md border border-border bg-bg-surface p-4">
          <DeptBreachChart data={deptData} />
        </div>
      </section>

      {/* Breach rate over time */}
      <section aria-labelledby="trend-chart-heading">
        <h2 id="trend-chart-heading" className="text-h3 text-text-secondary mb-3">
          Breach Rate Over Time
        </h2>
        <div className="rounded-md border border-border bg-bg-surface p-4">
          <BreachRateChart data={trendData} />
        </div>
      </section>
    </div>
  );
}

async function ActiveBreachesSection({ token }: { token: string }) {
  let breaches: SLABreach[] = [];
  try {
    breaches = await getAuthedJson<SLABreach[]>("grievance", "/sla/breaches?limit=4", token);
  } catch {
    // offline
  }

  const displayBreaches = breaches.slice(0, 3);
  const totalBreaches = breaches.length;

  return (
    <section aria-labelledby="active-breaches-heading">
      <div className="flex items-center justify-between mb-3">
        <h2 id="active-breaches-heading" className="text-h3 text-text-secondary">
          Active Breaches
        </h2>
        {totalBreaches > 0 && (
          <Link
            href="/grievances?status=escalated"
            className="text-small text-text-muted hover:text-text-secondary transition-colors duration-[80ms]"
          >
            View all {totalBreaches}
          </Link>
        )}
      </div>

      <div className="rounded-md border border-border overflow-hidden">
        {displayBreaches.length === 0 ? (
          <EmptyState
            title="No active SLA breaches"
            description="All open grievances are within their SLA window."
          />
        ) : (
          <table className="w-full text-small" aria-label="Active SLA breaches">
            <thead>
              <tr className="border-b border-border bg-bg-elevated">
                <th className="px-3 py-2 text-left text-text-muted font-medium">Tracking</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Dept</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Overdue</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Citizen</th>
              </tr>
            </thead>
            <tbody>
              {displayBreaches.map((b) => {
                // v_sla_breaches computes hours_overdue directly.
                const overdueH = Math.max(0, Math.round(b.hours_overdue ?? 0));
                return (
                  <tr
                    key={b.grievance_id}
                    className="border-b border-border-soft last:border-0 hover:bg-bg-surface transition-colors duration-[80ms]"
                  >
                    <td className="px-3 py-2">
                      <span className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm">
                        {b.tracking_no}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-text-secondary">{b.department_id ?? "—"}</td>
                    <td className="px-3 py-2">
                      <span className="text-status-error font-mono text-[12px]">
                        <AlertTriangle size={12} className="inline mr-1" aria-hidden />
                        {overdueH}h overdue
                      </span>
                    </td>
                    <td className="px-3 py-2 text-text-muted font-mono text-[12px]">
                      {b.citizen_id ? `${b.citizen_id.slice(0, 8)}…` : "—"}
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
export default async function SLAPage() {
  const officer = await requireOfficer();
  const token = officer.accessToken;

  return (
    <Shell>
      <div className="mb-6">
        <h1 className="text-h1 text-text-primary">SLA &amp; Escalations</h1>
      </div>

      {/* Stats */}
      <div className="mb-8">
        <Suspense
          fallback={
            <div className="grid grid-cols-4 gap-4">
              {[1, 2, 3, 4].map((i) => (
                <Skeleton key={i} className="h-24 rounded-md" />
              ))}
            </div>
          }
        >
          <SLAStatsSection token={token} />
        </Suspense>
      </div>

      {/* Charts */}
      <div className="mb-8">
        <Suspense fallback={<Skeleton className="h-80 rounded-md" />}>
          <SLAChartsSection token={token} />
        </Suspense>
      </div>

      {/* Active breaches table */}
      <Suspense fallback={<Skeleton className="h-48 rounded-md" />}>
        <ActiveBreachesSection token={token} />
      </Suspense>
    </Shell>
  );
}
