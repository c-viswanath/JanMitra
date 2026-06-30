"use client";

import { EmptyState } from "@/components/empty-state/empty-state";
import { StatusBadge } from "@/components/status/status-badge";
import type { EvalScenarioResult } from "@/lib/api/evals";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { useState } from "react";

interface ScenarioTableProps {
  results: EvalScenarioResult[];
}

type Filter = "all" | "failed";

export function ScenarioTable({ results }: ScenarioTableProps) {
  const [filter, setFilter] = useState<Filter>("all");

  const displayed = filter === "failed" ? results.filter((r) => !r.passed) : results;

  const failedCount = results.filter((r) => !r.passed).length;

  return (
    <div className="space-y-4">
      {/* Filter chips */}
      <fieldset aria-label="Scenario filter" className="flex items-center gap-2 border-0 p-0 m-0">
        <button
          type="button"
          onClick={() => setFilter("all")}
          aria-pressed={filter === "all"}
          className={[
            "px-3 py-1 rounded-sm text-small border transition-colors duration-[80ms]",
            filter === "all"
              ? "border-accent bg-[var(--accent-soft)] text-accent"
              : "border-border text-text-secondary hover:border-border hover:bg-bg-elevated",
          ].join(" ")}
        >
          All ({results.length})
        </button>
        <button
          type="button"
          onClick={() => setFilter("failed")}
          aria-pressed={filter === "failed"}
          className={[
            "px-3 py-1 rounded-sm text-small border transition-colors duration-[80ms]",
            filter === "failed"
              ? "border-status-error/40 bg-status-error/10 text-status-error"
              : "border-border text-text-secondary hover:border-border hover:bg-bg-elevated",
          ].join(" ")}
        >
          Failed ({failedCount})
        </button>
      </fieldset>

      {/* Table */}
      <div className="rounded-md border border-border overflow-hidden">
        {displayed.length === 0 ? (
          <EmptyState
            icon={CheckCircle2}
            title="No scenarios match this filter"
            description={
              filter === "failed"
                ? "All scenarios in this run passed."
                : "No scenarios found in this run."
            }
          />
        ) : (
          <table className="w-full text-small" aria-label="Eval scenario breakdown">
            <thead>
              <tr className="border-b border-border bg-bg-elevated">
                <th className="px-3 py-2 text-left text-text-muted font-medium w-36">ID</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium w-28">Category</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium w-20">Result</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium">Failure reason</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium w-24">Turns</th>
                <th className="px-3 py-2 text-left text-text-muted font-medium w-24">Cost</th>
              </tr>
            </thead>
            <tbody>
              {displayed.map((s) => (
                <tr
                  key={s.scenario_id}
                  className="border-b border-border-soft last:border-0 hover:bg-bg-surface transition-colors duration-[80ms]"
                >
                  <td className="px-3 py-2">
                    <span className="font-mono text-[12px] text-mono-fg bg-mono-bg px-1.5 py-0.5 rounded-sm">
                      {s.scenario_id}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-text-secondary">{s.category}</td>
                  <td className="px-3 py-2">
                    <StatusBadge tone={s.passed ? "ok" : "error"}>
                      {s.passed ? "pass" : "fail"}
                    </StatusBadge>
                  </td>
                  <td className="px-3 py-2 text-text-secondary">
                    {s.failure_reason ? (
                      <span className="flex items-center gap-1.5">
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
                  <td className="px-3 py-2 text-text-muted font-mono text-[12px] tabular-nums">
                    {s.turns_used}
                  </td>
                  <td className="px-3 py-2 text-text-muted font-mono text-[12px] tabular-nums">
                    ₹{s.cost_inr.toFixed(3)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
