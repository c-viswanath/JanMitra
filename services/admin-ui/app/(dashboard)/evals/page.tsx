import { AlertTriangle, ArrowUpRight, CheckCircle2, TrendingUp } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { EmptyState } from "@/components/empty-state/empty-state";
import { Shell } from "@/components/layout/shell";
import { Skeleton } from "@/components/skeleton/skeleton";
import { StatusBadge } from "@/components/status/status-badge";
import { listEvalRuns } from "@/lib/api/evals";
import type { EvalRunSummary, EvalScenarioResult } from "@/lib/api/evals";
import { requireOfficer } from "@/lib/auth/middleware";
import { formatDate } from "@/lib/utils/format";
import { CategoryChart, EvalTrendChart } from "./charts";
import type { CategoryDatum, TrendDatum } from "./charts";

// ---------------------------------------------------------------------------
// Category aggregation from results
// ---------------------------------------------------------------------------
function buildCategoryData(results: EvalScenarioResult[]): CategoryDatum[] {
  const map: Record<string, { passed: number; total: number }> = {};
  for (const r of results) {
    const cat = r.category;
    if (!map[cat]) map[cat] = { passed: 0, total: 0 };
    map[cat].total++;
    if (r.passed) map[cat].passed++;
  }
  return Object.entries(map)
    .sort(([, a], [, b]) => b.total - a.total)
    .map(([category, { passed, total }]) => ({
      category,
      passed,
      total,
      pct: total > 0 ? Math.round((passed / total) * 100) : 0,
    }));
}

function buildTrendData(runs: EvalRunSummary[]): TrendDatum[] {
  // runs are newest-first from the API; chart wants oldest-first
  return [...runs]
    .reverse()
    .slice(-30)
    .map((r, i) => ({
      run: r.git_sha ? r.git_sha.slice(0, 6) : `#${i + 1}`,
      pass_rate: Math.round(r.pass_rate * 100),
    }));
}

// ---------------------------------------------------------------------------
// Latest run summary card
// ---------------------------------------------------------------------------
interface LatestRunCardProps {
  latest: EvalRunSummary;
  previous: EvalRunSummary | undefined;
}

function LatestRunCard({ latest, previous }: LatestRunCardProps) {
  const pct = Math.round(latest.pass_rate * 100);
  const delta = previous != null ? Math.round((latest.pass_rate - previous.pass_rate) * 100) : null;

  const tone: "ok" | "warn" | "error" = pct >= 90 ? "ok" : pct >= 80 ? "warn" : "error";

  return (
    <div className="rounded-md border border-border bg-bg-surface p-4 mb-6">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-h3 text-text-secondary mb-2">Latest Run</p>
          <p className="text-small text-text-muted mb-3">
            {formatDate(latest.started_at)}
            {latest.git_sha && (
              <>
                {" · git: "}
                <span className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm">
                  {latest.git_sha.slice(0, 7)}
                </span>
              </>
            )}
            {latest.trigger && ` · ${latest.trigger}`}
          </p>
          <div className="flex items-baseline gap-3">
            <span
              className={`text-h1 tabular-nums ${tone === "ok" ? "text-status-ok" : tone === "warn" ? "text-status-warn" : "text-status-error"}`}
            >
              {pct}%
            </span>
            <span className="text-body text-text-secondary">
              {latest.passed}/{latest.total_scenarios} scenarios passed
            </span>
            {delta != null && (
              <span className={`text-small ${delta >= 0 ? "text-status-ok" : "text-status-error"}`}>
                {delta >= 0 ? "↑" : "↓"} {Math.abs(delta)}% vs previous
              </span>
            )}
          </div>
        </div>
        <StatusBadge tone={tone}>
          {tone === "ok" ? "passing" : tone === "warn" ? "sub-threshold" : "failing"}
        </StatusBadge>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main data section
// ---------------------------------------------------------------------------
async function EvalsContent({ token }: { token: string }) {
  let runs: EvalRunSummary[] = [];
  try {
    runs = await listEvalRuns(30, token);
  } catch {
    // service may be offline
  }

  if (runs.length === 0) {
    return (
      <EmptyState
        icon={TrendingUp}
        title="No eval runs yet"
        description="Run 'make eval' to generate the first eval run. Results will appear here."
      />
    );
  }

  const latest = runs[0];
  // Fetch full detail for category breakdown
  let results: EvalScenarioResult[] = [];
  try {
    const { getEvalRun } = await import("@/lib/api/evals");
    const detail = await getEvalRun(latest.run_id, token);
    results = detail.results;
  } catch {
    // offline
  }

  const categoryData = buildCategoryData(results);
  const trendData = buildTrendData(runs);
  const failedScenarios = results.filter((r) => !r.passed).slice(0, 5);
  const previous = runs[1];

  return (
    <>
      {/* Latest run summary */}
      <LatestRunCard latest={latest} previous={previous} />

      {/* Per-category chart */}
      <section aria-labelledby="category-chart-heading" className="mb-8">
        <h2 id="category-chart-heading" className="text-h3 text-text-secondary mb-3">
          By Category
        </h2>
        <div className="rounded-md border border-border bg-bg-surface p-4">
          <CategoryChart data={categoryData} />
        </div>
      </section>

      {/* Trend chart */}
      <section aria-labelledby="trend-chart-heading" className="mb-8">
        <h2 id="trend-chart-heading" className="text-h3 text-text-secondary mb-3">
          Trend (last {Math.min(runs.length, 30)} runs)
        </h2>
        <div className="rounded-md border border-border bg-bg-surface p-4">
          <EvalTrendChart data={trendData} />
        </div>
      </section>

      {/* Failed scenarios */}
      <section aria-labelledby="failed-heading">
        <div className="flex items-center justify-between mb-3">
          <h2 id="failed-heading" className="text-h3 text-text-secondary">
            Failed Scenarios
          </h2>
          {latest.failed > 0 && (
            <Link
              href={`/evals/${latest.run_id}`}
              className="text-small text-text-muted hover:text-text-secondary transition-colors duration-[80ms] flex items-center gap-1"
            >
              View all {latest.failed} <ArrowUpRight size={12} aria-hidden />
            </Link>
          )}
        </div>

        <div className="rounded-md border border-border overflow-hidden">
          {failedScenarios.length === 0 ? (
            <EmptyState
              icon={CheckCircle2}
              title="All scenarios passed"
              description="No failures in the latest run."
            />
          ) : (
            <table className="w-full text-small" aria-label="Failed eval scenarios">
              <thead>
                <tr className="border-b border-border bg-bg-elevated">
                  <th className="px-3 py-2 text-left text-text-muted font-medium">ID</th>
                  <th className="px-3 py-2 text-left text-text-muted font-medium">Category</th>
                  <th className="px-3 py-2 text-left text-text-muted font-medium">
                    Failure reason
                  </th>
                  <th className="px-3 py-2 text-left text-text-muted font-medium">Latency</th>
                </tr>
              </thead>
              <tbody>
                {failedScenarios.map((s) => (
                  <tr
                    key={s.scenario_id}
                    className="border-b border-border-soft last:border-0 hover:bg-bg-surface transition-colors duration-[80ms]"
                  >
                    <td className="px-3 py-2">
                      <Link
                        href={`/evals/${latest.run_id}`}
                        className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm hover:bg-bg-elevated transition-colors duration-[80ms]"
                      >
                        {s.scenario_id}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-text-secondary">{s.category}</td>
                    <td className="px-3 py-2 text-text-secondary">
                      {s.failure_reason ? (
                        <span className="flex items-center gap-1">
                          <AlertTriangle
                            size={12}
                            className="text-status-warn shrink-0"
                            aria-hidden
                          />
                          {s.failure_reason}
                        </span>
                      ) : (
                        <span className="text-text-muted">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-text-muted font-mono text-[12px]">
                      {s.cost_inr != null ? `₹${s.cost_inr.toFixed(3)}` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </section>
    </>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------
export default async function EvalsPage() {
  const officer = await requireOfficer();
  const token = officer.accessToken;

  return (
    <Shell>
      <div className="mb-6 flex items-start justify-between">
        <h1 className="text-h1 text-text-primary">Agent Evals</h1>
        <p className="text-small text-text-muted mt-1">Run nightly · 02:00 IST</p>
      </div>

      <Suspense
        fallback={
          <div className="space-y-6">
            <Skeleton className="h-32 rounded-md" />
            <Skeleton className="h-48 rounded-md" />
            <Skeleton className="h-40 rounded-md" />
            <Skeleton className="h-48 rounded-md" />
          </div>
        }
      >
        <EvalsContent token={token} />
      </Suspense>
    </Shell>
  );
}
