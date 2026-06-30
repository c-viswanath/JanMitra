"use client";

import { GrievanceDrawer } from "@/components/grievance/grievance-drawer";
import { GrievanceKanban } from "@/components/grievance/grievance-kanban";
import { GrievanceTable } from "@/components/grievance/grievance-table";
import { type GrievanceSummary, listGrievances } from "@/lib/api/grievances";
import { cn } from "@/lib/utils/cn";
import { LayoutGrid, List } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState, useTransition } from "react";

type GrievanceStatus =
  | "open"
  | "acknowledged"
  | "in_progress"
  | "resolved"
  | "closed"
  | "escalated"
  | "reopened";

const STATUS_CHIPS: { label: string; value: string }[] = [
  { label: "Open", value: "open" },
  { label: "In progress", value: "in_progress" },
  { label: "Resolved", value: "resolved" },
  { label: "Closed", value: "closed" },
];

// Map UI chip values to actual DB status values (canonical grievances.status
// enum: open/acknowledged/in_progress/resolved/closed/escalated/reopened).
const STATUS_MAP: Record<string, GrievanceStatus[]> = {
  open: ["open", "acknowledged", "reopened"],
  in_progress: ["in_progress", "escalated"],
  resolved: ["resolved"],
  closed: ["closed"],
};

interface Props {
  initialGrievances: GrievanceSummary[];
  initialView: "table" | "kanban";
  initialStatus: string;
  officerToken: string;
}

export function GrievancesView({
  initialGrievances,
  initialView,
  initialStatus,
  officerToken,
}: Props) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [, startTransition] = useTransition();

  const [view, setView] = useState<"table" | "kanban">(initialView);
  const [activeStatuses, setActiveStatuses] = useState<string[]>(() => {
    if (!initialStatus) return ["open"];
    return initialStatus.split(",").filter(Boolean);
  });
  const [grievances, setGrievances] = useState<GrievanceSummary[]>(initialGrievances);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const updateURL = useCallback(
    (newView: string, statuses: string[]) => {
      const params = new URLSearchParams(searchParams.toString());
      params.set("view", newView);
      if (statuses.length > 0) {
        params.set("status", statuses.join(","));
      } else {
        params.delete("status");
      }
      startTransition(() => {
        router.replace(`${pathname}?${params.toString()}`, { scroll: false });
      });
    },
    [router, pathname, searchParams]
  );

  function toggleView(v: "table" | "kanban") {
    setView(v);
    updateURL(v, activeStatuses);
  }

  function toggleStatus(chip: string) {
    const next = activeStatuses.includes(chip)
      ? activeStatuses.filter((s) => s !== chip)
      : [...activeStatuses, chip];
    setActiveStatuses(next);
    updateURL(view, next);
    // Refetch
    const dbStatuses = next.flatMap((c) => STATUS_MAP[c] ?? []);
    if (dbStatuses.length === 0) {
      setGrievances([]);
      return;
    }
    setLoading(true);
    listGrievances({ status: dbStatuses.join(","), limit: 100 }, officerToken)
      .then(setGrievances)
      .finally(() => setLoading(false));
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Page header */}
      <div className="flex items-center justify-between">
        <h1 className="text-h1 text-text-primary font-semibold tracking-tight">Grievances</h1>
        <fieldset
          className="flex items-center gap-1 rounded-md border border-border bg-bg-surface p-0.5"
          aria-label="View toggle"
        >
          <button
            type="button"
            onClick={() => toggleView("table")}
            aria-pressed={view === "table"}
            aria-label="Table view"
            className={cn(
              "flex items-center gap-1.5 rounded-sm px-2.5 py-1 text-small",
              "transition-colors duration-[80ms]",
              view === "table"
                ? "bg-bg-elevated text-text-primary"
                : "text-text-secondary hover:text-text-primary"
            )}
          >
            <List size={14} aria-hidden />
            Table
          </button>
          <button
            type="button"
            onClick={() => toggleView("kanban")}
            aria-pressed={view === "kanban"}
            aria-label="Kanban view"
            className={cn(
              "flex items-center gap-1.5 rounded-sm px-2.5 py-1 text-small",
              "transition-colors duration-[80ms]",
              view === "kanban"
                ? "bg-bg-elevated text-text-primary"
                : "text-text-secondary hover:text-text-primary"
            )}
          >
            <LayoutGrid size={14} aria-hidden />
            Kanban
          </button>
        </fieldset>
      </div>

      {/* Filter chips */}
      <fieldset className="flex flex-wrap items-center gap-2" aria-label="Status filters">
        {STATUS_CHIPS.map((chip) => (
          <button
            type="button"
            key={chip.value}
            onClick={() => toggleStatus(chip.value)}
            aria-pressed={activeStatuses.includes(chip.value)}
            className={cn(
              "h-7 rounded-md border px-3 text-small font-medium",
              "transition-colors duration-[80ms]",
              activeStatuses.includes(chip.value)
                ? "border-accent bg-accent-soft text-accent"
                : "border-border bg-bg-surface text-text-secondary hover:bg-bg-elevated hover:text-text-primary"
            )}
          >
            {chip.label}
          </button>
        ))}
      </fieldset>

      {/* Main content */}
      {view === "table" ? (
        <GrievanceTable
          grievances={grievances}
          loading={loading}
          onRowClick={(g) => setSelectedId(g.grievance_id)}
        />
      ) : (
        <GrievanceKanban
          grievances={grievances}
          loading={loading}
          onCardClick={(g) => setSelectedId(g.grievance_id)}
        />
      )}

      {/* Drawer */}
      {selectedId && (
        <GrievanceDrawer
          grievanceId={selectedId}
          onClose={() => setSelectedId(null)}
          officerToken={officerToken}
        />
      )}
    </div>
  );
}
