"use client";

import { ConsentGate } from "@/components/consent-gate/consent-gate";
import { DataTable } from "@/components/data-table/data-table";
import { IDPill } from "@/components/status/id-pill";
import { StatusBadge } from "@/components/status/status-badge";
import { Drawer, DrawerContent } from "@/components/ui/drawer";
import type { ConversationSummary } from "@/lib/api/conversations";
import { cn } from "@/lib/utils/cn";
import { formatINR, formatRelativeTime } from "@/lib/utils/format";
import type { ColumnDef } from "@tanstack/react-table";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { ConversationDrawer } from "./conversation-drawer";

// ── Tone mapping for conversation status ──────────────────────────────────────

type Tone = "ok" | "warn" | "error" | "info" | "neutral";

function statusTone(status: string): Tone {
  switch (status) {
    case "closed":
      return "ok";
    case "open":
      return "info";
    case "error":
      return "error";
    case "handed_off":
      return "warn";
    default:
      return "neutral";
  }
}

const CHANNEL_LABELS: Record<string, string> = {
  voice: "Voice",
  whatsapp: "WhatsApp",
  sms: "SMS",
  web: "Web",
};

const LANG_LABELS: Record<string, string> = {
  or: "Odia",
  hi: "Hindi",
  en: "English",
  sat: "Santali",
  kxl: "Kui",
  hoc: "Ho",
};

// ── Filter state ──────────────────────────────────────────────────────────────

interface Filters {
  period: string;
  channel: string;
  language: string;
  filed: string;
}

interface FilterChipGroup {
  key: keyof Filters;
  options: { label: string; value: string }[];
}

const FILTER_GROUPS: FilterChipGroup[] = [
  {
    key: "period",
    options: [
      { label: "Today", value: "today" },
      { label: "Week", value: "week" },
      { label: "Month", value: "month" },
      { label: "All", value: "all" },
    ],
  },
  {
    key: "channel",
    options: [
      { label: "Voice", value: "voice" },
      { label: "WhatsApp", value: "whatsapp" },
      { label: "SMS", value: "sms" },
      { label: "Web", value: "web" },
    ],
  },
  {
    key: "language",
    options: [
      { label: "Odia", value: "or" },
      { label: "Hindi", value: "hi" },
      { label: "English", value: "en" },
      { label: "Santali", value: "sat" },
      { label: "Kui", value: "kxl" },
      { label: "Ho", value: "hoc" },
    ],
  },
  {
    key: "filed",
    options: [
      { label: "Filed: Yes", value: "yes" },
      { label: "Filed: No", value: "no" },
    ],
  },
];

// ── Column definitions ────────────────────────────────────────────────────────

const columns: ColumnDef<ConversationSummary>[] = [
  {
    accessorKey: "started_at",
    header: "Started",
    cell: ({ row }) => (
      <span className="font-mono text-[12px] text-text-muted whitespace-nowrap">
        {new Date(row.original.started_at).toLocaleTimeString("en-IN", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        })}
      </span>
    ),
  },
  {
    accessorKey: "channel",
    header: "Channel",
    cell: ({ row }) => (
      <span className="text-small text-text-secondary">
        {CHANNEL_LABELS[row.original.channel] ?? row.original.channel}
      </span>
    ),
  },
  {
    id: "citizen",
    header: "Citizen",
    cell: ({ row }) => {
      const { citizen_name, citizen_id } = row.original;
      if (citizen_name && citizen_id) {
        return (
          <ConsentGate
            citizenId={citizen_id}
            field="name"
            purpose="grievance_management"
            maskedValue={citizen_name}
          />
        );
      }
      if (citizen_id) {
        return <IDPill id={citizen_id} />;
      }
      return <span className="text-small text-text-muted">anonymous</span>;
    },
  },
  {
    accessorKey: "language_detected",
    header: "Lang",
    cell: ({ row }) => {
      const lang = row.original.language_detected ?? "";
      return (
        <span className="font-mono text-nano text-text-secondary uppercase">
          {LANG_LABELS[lang] ? lang : lang || "—"}
        </span>
      );
    },
  },
  {
    accessorKey: "outcome",
    header: "Status",
    cell: ({ row }) => (
      <StatusBadge tone={statusTone(row.original.outcome)}>{row.original.outcome}</StatusBadge>
    ),
  },
  {
    id: "last_turn",
    header: "Last turn",
    cell: ({ row }) => {
      const ts = row.original.last_message_at ?? row.original.ended_at ?? row.original.started_at;
      return (
        <span className="text-small text-text-muted whitespace-nowrap">
          {formatRelativeTime(ts)}
        </span>
      );
    },
  },
  {
    accessorKey: "tool_count",
    header: "Tools",
    cell: ({ row }) => (
      <span className="text-small text-text-secondary text-right block">
        {row.original.tool_count}
      </span>
    ),
  },
  {
    id: "cost",
    header: "Cost",
    cell: ({ row }) => {
      const cost = row.original.total_cost_inr;
      return (
        <span className="font-mono text-[12px] text-text-secondary whitespace-nowrap">
          {cost != null ? formatINR(Number.parseFloat(cost)) : "—"}
        </span>
      );
    },
  },
];

// ── Main client component ─────────────────────────────────────────────────────

interface ConversationsClientProps {
  initialData: ConversationSummary[];
  initialFilters: Filters;
}

export function ConversationsClient({ initialData, initialFilters }: ConversationsClientProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [filters, setFilters] = useState<Filters>(initialFilters);
  const [selectedConv, setSelectedConv] = useState<ConversationSummary | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  // Push filter state to URL so back-navigation restores it
  const setFilter = useCallback(
    (key: keyof Filters, value: string) => {
      const next = { ...filters, [key]: filters[key] === value ? "" : value };
      setFilters(next);
      const params = new URLSearchParams(searchParams.toString());
      for (const [k, v] of Object.entries(next)) {
        if (v) params.set(k, v);
        else params.delete(k);
      }
      router.replace(`?${params.toString()}`, { scroll: false });
    },
    [filters, router, searchParams]
  );

  // Client-side filter on the initial data (server filtering handles pagination)
  const filteredData = useMemo(() => {
    return initialData.filter((conv) => {
      if (filters.channel && conv.channel !== filters.channel) return false;
      if (filters.language && conv.language_detected !== filters.language) return false;
      if (filters.filed === "yes" && conv.outcome !== "filed") return false;
      if (filters.filed === "no" && conv.outcome === "filed") return false;
      return true;
    });
  }, [initialData, filters]);

  // Build flat filter chips for DataTable
  const filterChips = useMemo(
    () =>
      FILTER_GROUPS.flatMap((group) =>
        group.options.map((opt) => ({
          label: opt.label,
          active: filters[group.key] === opt.value,
          onToggle: () => setFilter(group.key, opt.value),
        }))
      ),
    [filters, setFilter]
  );

  function handleRowClick(conv: ConversationSummary) {
    setSelectedConv(conv);
    setDrawerOpen(true);
    // Update URL with conversation id so it's bookmarkable
    const params = new URLSearchParams(searchParams.toString());
    params.set("conv", conv.conversation_id);
    router.replace(`?${params.toString()}`, { scroll: false });
  }

  function handleDrawerClose() {
    setDrawerOpen(false);
    // Remove conv param from URL
    const params = new URLSearchParams(searchParams.toString());
    params.delete("conv");
    router.replace(`?${params.toString()}`, { scroll: false });
  }

  return (
    <>
      {/* Main list: dims when drawer open */}
      <div
        className={cn(
          "transition-opacity duration-[200ms]",
          drawerOpen && "opacity-50 pointer-events-none"
        )}
      >
        <DataTable
          columns={columns}
          data={filteredData}
          onRowClick={handleRowClick}
          filters={filterChips}
          emptyTitle="No conversations"
          emptyDescription="Conversations appear here as citizens call in."
          skeletonRows={10}
        />
      </div>

      {/* Right drawer */}
      <Drawer
        open={drawerOpen}
        onOpenChange={(open) => {
          if (!open) handleDrawerClose();
        }}
      >
        <DrawerContent>
          {selectedConv && (
            <ConversationDrawer conversation={selectedConv} onClose={handleDrawerClose} />
          )}
        </DrawerContent>
      </Drawer>
    </>
  );
}
