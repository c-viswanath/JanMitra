import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Shell } from "@/components/layout/shell";
import { Skeleton } from "@/components/skeleton/skeleton";
import { StatusBadge } from "@/components/status/status-badge";
import { getEvalRun } from "@/lib/api/evals";
import { requireOfficer } from "@/lib/auth/middleware";
import { formatDate } from "@/lib/utils/format";
import { ScenarioTable } from "./scenario-table";

// ---------------------------------------------------------------------------
// Run detail content (Server Component — fetch happens here)
// ---------------------------------------------------------------------------
async function RunDetailContent({
  runId,
  token,
}: {
  runId: string;
  token: string;
}) {
  let detail: Awaited<ReturnType<typeof getEvalRun>>;
  try {
    detail = await getEvalRun(runId, token);
  } catch {
    notFound();
  }

  const pct = Math.round(detail.pass_rate * 100);
  const tone: "ok" | "warn" | "error" = pct >= 90 ? "ok" : pct >= 80 ? "warn" : "error";

  // Total cost across all scenarios
  const totalCost = detail.results.reduce((sum, r) => sum + (r.cost_inr ?? 0), 0);
  const avgTurns =
    detail.results.length > 0
      ? (detail.results.reduce((sum, r) => sum + r.turns_used, 0) / detail.results.length).toFixed(
          1
        )
      : "—";

  return (
    <>
      {/* Run summary card */}
      <div className="rounded-md border border-border bg-bg-surface p-4 mb-8">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1 min-w-0">
            <p className="text-h3 text-text-secondary">Run summary</p>
            <p className="text-small text-text-muted">
              {formatDate(detail.started_at)}
              {detail.finished_at && ` — ${formatDate(detail.finished_at)}`}
              {detail.trigger && ` · ${detail.trigger}`}
            </p>

            {detail.git_sha && (
              <p className="text-small text-text-muted">
                git:{" "}
                <span className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm">
                  {detail.git_sha.slice(0, 7)}
                </span>
              </p>
            )}
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <StatusBadge tone={tone}>
              {tone === "ok" ? "passing" : tone === "warn" ? "sub-threshold" : "failing"}
            </StatusBadge>
          </div>
        </div>

        {/* Quick stats row */}
        <div className="mt-4 grid grid-cols-4 gap-4 border-t border-border pt-4">
          <div>
            <p className="text-h3 text-text-secondary mb-1">Pass rate</p>
            <p
              className={`text-h2 tabular-nums ${
                tone === "ok"
                  ? "text-status-ok"
                  : tone === "warn"
                    ? "text-status-warn"
                    : "text-status-error"
              }`}
            >
              {pct}%
            </p>
          </div>
          <div>
            <p className="text-h3 text-text-secondary mb-1">Passed</p>
            <p className="text-h2 tabular-nums text-text-primary">{detail.passed}</p>
          </div>
          <div>
            <p className="text-h3 text-text-secondary mb-1">Failed</p>
            <p
              className={`text-h2 tabular-nums ${
                detail.failed > 0 ? "text-status-error" : "text-text-primary"
              }`}
            >
              {detail.failed}
            </p>
          </div>
          <div>
            <p className="text-h3 text-text-secondary mb-1">Total cost</p>
            <p className="text-h2 tabular-nums text-text-primary font-mono">
              ₹{totalCost.toFixed(3)}
            </p>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-2 gap-4">
          <div>
            <p className="text-h3 text-text-secondary mb-1">Avg turns</p>
            <p className="text-body tabular-nums text-text-secondary">{avgTurns}</p>
          </div>
          <div>
            <p className="text-h3 text-text-secondary mb-1">Total scenarios</p>
            <p className="text-body tabular-nums text-text-secondary">{detail.total_scenarios}</p>
          </div>
        </div>
      </div>

      {/* Per-scenario table with client-side filter chips */}
      <section aria-labelledby="scenarios-heading">
        <h2 id="scenarios-heading" className="text-h3 text-text-secondary mb-3">
          Scenario Breakdown
        </h2>
        <ScenarioTable results={detail.results} />
      </section>
    </>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------
export default async function EvalRunDetailPage({
  params,
}: {
  params: Promise<{ run_id: string }>;
}) {
  const officer = await requireOfficer();
  const token = officer.accessToken;
  const { run_id: runId } = await params;

  return (
    <Shell>
      {/* Breadcrumb */}
      <div className="mb-6">
        <Link
          href="/evals"
          className="inline-flex items-center gap-1 text-small text-text-muted hover:text-text-secondary transition-colors duration-[80ms] mb-3"
        >
          <ChevronLeft size={14} aria-hidden />
          Agent Evals
        </Link>
        <h1 className="text-h1 text-text-primary">
          Run{" "}
          <span className="font-mono text-[20px] text-mono-fg bg-mono-bg px-2 py-0.5 rounded-sm">
            {runId.slice(0, 8)}
          </span>
        </h1>
      </div>

      <Suspense
        fallback={
          <div className="space-y-6">
            <Skeleton className="h-48 rounded-md" />
            <Skeleton className="h-64 rounded-md" />
          </div>
        }
      >
        <RunDetailContent runId={runId} token={token} />
      </Suspense>
    </Shell>
  );
}
