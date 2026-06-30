"use client";

// NOTE: Drag-and-drop is intentionally NOT implemented in Phase 5 v1.
// Officers change grievance status using the drawer action buttons
// (Reply / Escalate / Resolve). DnD would require optimistic mutation
// plumbing that adds scope without adding pilot value; defer to v1.1.

import { Skeleton } from "@/components/skeleton/skeleton";
import { IDPill } from "@/components/status/id-pill";
import { SLABar } from "@/components/status/sla-bar";
import type { GrievanceSummary } from "@/lib/api/grievances";
import { cn } from "@/lib/utils/cn";

type Column = {
  id: string;
  label: string;
  statuses: GrievanceSummary["status"][];
};

const COLUMNS: Column[] = [
  { id: "open", label: "Open", statuses: ["filed", "acknowledged"] },
  { id: "in_progress", label: "In progress", statuses: ["in_progress", "escalated"] },
  { id: "resolved", label: "Resolved", statuses: ["resolved"] },
  { id: "closed", label: "Closed", statuses: ["closed"] },
];

interface Props {
  grievances: GrievanceSummary[];
  loading?: boolean;
  onCardClick?: (g: GrievanceSummary) => void;
}

export function GrievanceKanban({ grievances, loading = false, onCardClick }: Props) {
  return (
    <div className="grid grid-cols-4 gap-4">
      {COLUMNS.map((col) => {
        const cards = grievances.filter((g) => col.statuses.includes(g.status));

        return (
          <div key={col.id} className="flex flex-col gap-2">
            {/* Column header */}
            <div className="flex items-center justify-between px-1">
              <span className="text-nano font-semibold text-text-secondary uppercase tracking-wider">
                {col.label}
              </span>
              <span className="text-nano text-text-muted font-mono">
                {loading ? "…" : cards.length}
              </span>
            </div>

            {/* Cards */}
            <div className="flex flex-col gap-2">
              {loading ? (
                <>
                  <Skeleton className="h-24 rounded-md" />
                  <Skeleton className="h-24 rounded-md" />
                  <Skeleton className="h-20 rounded-md" />
                </>
              ) : cards.length === 0 ? (
                <div className="rounded-md border border-border-soft bg-bg-surface px-3 py-4 text-center">
                  <p className="text-nano text-text-muted">No grievances</p>
                </div>
              ) : (
                cards.map((g) => (
                  <KanbanCard key={g.grievance_id} grievance={g} onClick={onCardClick} />
                ))
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function KanbanCard({
  grievance: g,
  onClick,
}: {
  grievance: GrievanceSummary;
  onClick?: (g: GrievanceSummary) => void;
}) {
  const filedAt = new Date(g.filed_at);
  const deadline = new Date(filedAt.getTime() + 48 * 60 * 60 * 1000);
  const showSLA = g.status !== "resolved" && g.status !== "closed";

  return (
    <button
      type="button"
      onClick={() => onClick?.(g)}
      className={cn(
        "w-full rounded-md border border-border bg-bg-surface",
        "px-3 py-3 text-left",
        "hover:bg-bg-elevated transition-colors duration-[80ms]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]"
      )}
    >
      {/* Tracking number */}
      <div className="mb-1.5">
        <IDPill id={g.tracking_no} />
      </div>

      {/* Title */}
      <p className="text-small text-text-primary line-clamp-2 mb-2">
        {g.title ?? <span className="text-text-muted italic">No title</span>}
      </p>

      {/* Dept tag */}
      {g.department_id && (
        <span className="inline-block font-mono text-nano uppercase tracking-wider text-text-muted mb-2">
          {g.department_id}
        </span>
      )}

      {/* SLA bar */}
      {showSLA && <SLABar deadline={deadline} fromTime={filedAt} className="mt-1" />}
    </button>
  );
}
