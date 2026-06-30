"use client";

import { DataTable } from "@/components/data-table/data-table";
import { IDPill } from "@/components/status/id-pill";
import { StatusBadge } from "@/components/status/status-badge";
import type { GrievanceSummary } from "@/lib/api/grievances";
import { formatRelativeTime } from "@/lib/utils/format";
import type { ColumnDef } from "@tanstack/react-table";
import { useMemo } from "react";

type GrievanceStatus = GrievanceSummary["status"];
type StatusTone = "ok" | "warn" | "error" | "info" | "neutral";

const STATUS_TONES: Record<GrievanceStatus, StatusTone> = {
  filed: "neutral",
  acknowledged: "info",
  in_progress: "info",
  escalated: "warn",
  resolved: "ok",
  closed: "neutral",
};

const STATUS_LABELS: Record<GrievanceStatus, string> = {
  filed: "Filed",
  acknowledged: "Ack'd",
  in_progress: "In progress",
  escalated: "Escalated",
  resolved: "Resolved",
  closed: "Closed",
};

interface Props {
  grievances: GrievanceSummary[];
  loading?: boolean;
  onRowClick?: (g: GrievanceSummary) => void;
}

/**
 * Dense table of grievances.
 * Default sort: SLA-breached first, then deadline ascending.
 * The sort is applied on the server-returned data (or from API).
 * Column order: Tracking | Filed | Dept | Title | Status | SLA
 */
export function GrievanceTable({ grievances, loading = false, onRowClick }: Props) {
  const columns = useMemo<ColumnDef<GrievanceSummary>[]>(
    () => [
      {
        id: "tracking_no",
        header: "Tracking",
        cell: ({ row }) => <IDPill id={row.original.tracking_no} />,
      },
      {
        id: "filed_at",
        header: "Filed",
        cell: ({ row }) => (
          <span className="text-text-muted text-small whitespace-nowrap">
            {formatRelativeTime(row.original.filed_at)}
          </span>
        ),
      },
      {
        id: "department_id",
        header: "Dept",
        cell: ({ row }) => (
          <span className="font-mono text-nano text-text-secondary uppercase tracking-wide">
            {row.original.department_id ?? "—"}
          </span>
        ),
      },
      {
        id: "title",
        header: "Title",
        cell: ({ row }) => (
          <span
            className="text-text-primary text-small max-w-[280px] truncate block"
            title={row.original.title ?? undefined}
          >
            {row.original.title ?? <span className="text-text-muted italic">No title</span>}
          </span>
        ),
      },
      {
        id: "status",
        header: "Status",
        cell: ({ row }) => {
          const s = row.original.status;
          return <StatusBadge tone={STATUS_TONES[s]}>{STATUS_LABELS[s]}</StatusBadge>;
        },
      },
      {
        id: "sla",
        header: "SLA",
        cell: () => {
          // sla_resolution_by is not in GrievanceSummary (list endpoint).
          // The drawer fetches GrievanceDetail which includes the real SLA value.
          return <span className="text-text-muted text-[11px]">—</span>;
        },
      },
    ],
    []
  );

  // Sort: resolved/closed last, then oldest-filed first (no client-side deadline estimate).
  const sorted = useMemo(() => {
    return [...grievances].sort((a, b) => {
      if (a.status === "resolved" || a.status === "closed") return 1;
      if (b.status === "resolved" || b.status === "closed") return -1;
      return new Date(a.filed_at).getTime() - new Date(b.filed_at).getTime();
    });
  }, [grievances]);

  return (
    <DataTable
      columns={columns}
      data={sorted}
      loading={loading}
      onRowClick={onRowClick}
      skeletonRows={10}
      emptyTitle="No grievances"
      emptyDescription="When citizens file grievances, they will appear here."
    />
  );
}
