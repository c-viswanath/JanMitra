"use client";

import { Shell } from "@/components/layout/shell";
import { IDPill } from "@/components/status/id-pill";
import { StatusBadge } from "@/components/status/status-badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import type { AuditEntry } from "@/lib/api/audit";
import { formatDate } from "@/lib/utils/format";
import { redactIp } from "@/lib/utils/redact";
import { ChevronDown, Filter } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

type TimeRange = "today" | "7d" | "30d" | "custom";

interface FilterState {
  range: TimeRange;
  customFrom: string;
  customTo: string;
  actors: string[];
  actions: string[];
  resourceTypes: string[];
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function rangeToParams(f: FilterState): { from: string; to: string } {
  const now = new Date();
  const to = now.toISOString();
  if (f.range === "custom") {
    return { from: f.customFrom, to: f.customTo || to };
  }
  const ms = { today: 86_400_000, "7d": 7 * 86_400_000, "30d": 30 * 86_400_000 }[f.range];
  return { from: new Date(now.getTime() - ms).toISOString(), to };
}

function actionTone(action: string): "ok" | "warn" | "error" | "info" | "neutral" {
  if (action.includes("block") || action.includes("error") || action.includes("breach"))
    return "error";
  if (action.includes("warn") || action.includes("escalat")) return "warn";
  if (action.includes("read") || action.includes("lookup")) return "info";
  if (action.includes("resolv") || action.includes("grant")) return "ok";
  return "neutral";
}

function roleTone(actorType: string): "ok" | "warn" | "error" | "info" | "neutral" {
  if (actorType === "officer") return "info";
  if (actorType === "admin") return "warn";
  if (actorType === "orchestrator" || actorType === "agent_ai") return "neutral";
  return "neutral";
}

// ---------------------------------------------------------------------------
// JSON modal
// ---------------------------------------------------------------------------

function JsonModal({
  entry,
  open,
  onClose,
}: {
  entry: AuditEntry | null;
  open: boolean;
  onClose: () => void;
}) {
  if (!entry) return null;

  const payload = {
    log_id: entry.log_id,
    actor_type: entry.actor_type,
    actor_id: entry.actor_id,
    action: entry.action,
    resource_type: entry.resource_type,
    resource_id: entry.resource_id,
    purpose: entry.purpose,
    consent_id: entry.consent_id,
    ip_address: redactIp(entry.ip_address), // redacted — keep first 2 octets (v4) / 64 bits (v6)
    details: entry.details,
    created_at: entry.created_at,
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v) onClose();
      }}
    >
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Audit entry</DialogTitle>
        </DialogHeader>
        <div className="text-text-secondary text-small mb-2 font-mono">{entry.log_id}</div>
        <pre
          className={[
            "rounded-md border border-border bg-mono-bg text-mono-fg",
            "font-mono text-[12px] leading-relaxed",
            "max-h-96 overflow-auto p-4",
          ].join(" ")}
        >
          {JSON.stringify(payload, null, 2)}
        </pre>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Filter chip
// ---------------------------------------------------------------------------

function FilterChip({
  label,
  active,
  onClick,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={[
        "inline-flex items-center rounded-sm border px-2.5 py-1 text-[12px] font-medium",
        "transition-colors duration-[80ms] select-none",
        active
          ? "border-accent bg-[var(--accent-soft)] text-accent"
          : "border-border bg-bg-surface text-text-secondary hover:bg-bg-elevated hover:text-text-primary",
      ].join(" ")}
    >
      {label}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Multi-select dropdown (inline, minimal)
// ---------------------------------------------------------------------------

function MultiSelect({
  label,
  options,
  selected,
  onChange,
}: {
  label: string;
  options: string[];
  selected: string[];
  onChange: (v: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  function toggle(v: string) {
    onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v]);
  }

  const displayLabel =
    selected.length === 0
      ? label
      : selected.length === 1
        ? selected[0]
        : `${selected[0]} +${selected.length - 1}`;

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((p) => !p)}
        className={[
          "inline-flex items-center gap-1 rounded-sm border px-2.5 py-1 text-[12px] font-medium",
          "transition-colors duration-[80ms] select-none",
          selected.length > 0
            ? "border-accent bg-[var(--accent-soft)] text-accent"
            : "border-border bg-bg-surface text-text-secondary hover:bg-bg-elevated hover:text-text-primary",
        ].join(" ")}
      >
        {displayLabel}
        <ChevronDown size={12} />
      </button>
      {open && options.length > 0 && (
        <div className="absolute left-0 top-8 z-50 min-w-[160px] rounded-md border border-border bg-bg-elevated">
          {options.map((opt) => (
            <button
              key={opt}
              type="button"
              onClick={() => toggle(opt)}
              className={[
                "flex w-full items-center gap-2 px-3 py-1.5 text-[12px]",
                "hover:bg-bg-surface transition-colors duration-[80ms]",
                selected.includes(opt) ? "text-text-primary" : "text-text-secondary",
              ].join(" ")}
            >
              <span
                className={[
                  "inline-block h-3 w-3 rounded-sm border",
                  selected.includes(opt) ? "border-accent bg-accent" : "border-border bg-bg-base",
                ].join(" ")}
              />
              {opt}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function AuditPage() {
  const [filters, setFilters] = useState<FilterState>({
    range: "today",
    customFrom: "",
    customTo: "",
    actors: [],
    actions: [],
    resourceTypes: [],
  });
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<AuditEntry | null>(null);
  const [showCustom, setShowCustom] = useState(false);

  // Derived filter options from loaded data
  const [knownActors, setKnownActors] = useState<string[]>([]);
  const [knownActions, setKnownActions] = useState<string[]>([]);
  const [knownResourceTypes, setKnownResourceTypes] = useState<string[]>([]);

  const fetchEntries = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const { from, to } = rangeToParams(filters);
      const params = new URLSearchParams({ from, to, limit: "200" });
      if (filters.actors.length === 1) params.set("actor", filters.actors[0]);
      if (filters.actions.length === 1) params.set("action", filters.actions[0]);
      if (filters.resourceTypes.length === 1) params.set("resource_type", filters.resourceTypes[0]);

      const res = await fetch(`/api/proxy/audit/feed?${params.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as AuditEntry[];
      setEntries(data);

      // Collect distinct values for filter dropdowns
      const actors = [...new Set(data.map((e) => e.actor_type))].sort();
      const actions = [...new Set(data.map((e) => e.action))].sort();
      const rts = [...new Set(data.map((e) => e.resource_type).filter(Boolean) as string[])].sort();
      setKnownActors(actors);
      setKnownActions(actions);
      setKnownResourceTypes(rts);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load audit log");
      setEntries([]);
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    fetchEntries();
  }, [fetchEntries]);

  // Client-side filter for multi-select when >1 value selected
  const visible = entries.filter((e) => {
    if (filters.actors.length > 1 && !filters.actors.includes(e.actor_type)) return false;
    if (filters.actions.length > 1 && !filters.actions.includes(e.action)) return false;
    if (
      filters.resourceTypes.length > 1 &&
      e.resource_type &&
      !filters.resourceTypes.includes(e.resource_type)
    )
      return false;
    return true;
  });

  function setRange(r: TimeRange) {
    setFilters((p) => ({ ...p, range: r }));
    if (r === "custom") setShowCustom(true);
    else setShowCustom(false);
  }

  return (
    <Shell>
      {/* Page header */}
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-h1 text-text-primary">Audit Log</h1>
        <div className="flex items-center gap-1.5 text-text-muted text-small">
          <Filter size={13} />
          <span>{visible.length} entries</span>
        </div>
      </div>

      {/* Filters */}
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {/* Time range chips */}
        <div className="flex items-center gap-1.5">
          {(["today", "7d", "30d", "custom"] as TimeRange[]).map((r) => (
            <FilterChip
              key={r}
              label={
                r === "7d" ? "7 days" : r === "30d" ? "30 days" : r === "today" ? "Today" : "Custom"
              }
              active={filters.range === r}
              onClick={() => setRange(r)}
            />
          ))}
        </div>

        <div className="h-4 w-px bg-border" />

        {/* Multi-selects */}
        <MultiSelect
          label="Actor"
          options={knownActors}
          selected={filters.actors}
          onChange={(v) => setFilters((p) => ({ ...p, actors: v }))}
        />
        <MultiSelect
          label="Action"
          options={knownActions}
          selected={filters.actions}
          onChange={(v) => setFilters((p) => ({ ...p, actions: v }))}
        />
        <MultiSelect
          label="Resource type"
          options={knownResourceTypes}
          selected={filters.resourceTypes}
          onChange={(v) => setFilters((p) => ({ ...p, resourceTypes: v }))}
        />
      </div>

      {/* Custom date range */}
      {showCustom && (
        <div className="mb-4 flex items-center gap-3 rounded-md border border-border bg-bg-surface px-4 py-3">
          <label className="text-text-secondary text-small" htmlFor="from-date">
            From
          </label>
          <Input
            id="from-date"
            type="datetime-local"
            value={filters.customFrom}
            onChange={(e) => setFilters((p) => ({ ...p, customFrom: e.target.value }))}
            className="w-48"
          />
          <label className="text-text-secondary text-small" htmlFor="to-date">
            To
          </label>
          <Input
            id="to-date"
            type="datetime-local"
            value={filters.customTo}
            onChange={(e) => setFilters((p) => ({ ...p, customTo: e.target.value }))}
            className="w-48"
          />
          <Button variant="primary" size="sm" onClick={fetchEntries} disabled={!filters.customFrom}>
            Apply
          </Button>
        </div>
      )}

      {/* Table */}
      <div className="rounded-md border border-border bg-bg-surface">
        {/* Header */}
        <div
          className={["grid border-b border-border px-3", "text-h3 text-text-muted"].join(" ")}
          style={{
            gridTemplateColumns: "160px 180px 160px 120px 1fr",
            height: 32,
            alignItems: "center",
          }}
        >
          <span>Time</span>
          <span>Actor</span>
          <span>Action</span>
          <span>Resource type</span>
          <span>Resource ID / Citizen</span>
        </div>

        {/* Rows */}
        {loading && (
          <div className="space-y-0">
            {Array.from({ length: 8 }).map((_, i) => (
              <div
                // biome-ignore lint/suspicious/noArrayIndexKey: anonymous skeleton rows have no stable id
                key={i}
                className="h-8 animate-pulse border-b border-border-soft bg-bg-surface last:border-0"
                style={{ animationDelay: `${i * 60}ms` }}
              />
            ))}
          </div>
        )}

        {!loading && error && (
          <div className="flex items-center gap-2 px-4 py-8 text-status-error text-small">
            <span>{error}</span>
            <Button variant="ghost" size="sm" onClick={fetchEntries}>
              Retry
            </Button>
          </div>
        )}

        {!loading && !error && visible.length === 0 && (
          <div className="px-4 py-8 text-center text-text-muted text-small">
            No audit entries for the selected filters.
          </div>
        )}

        {!loading && !error && visible.length > 0 && (
          <div>
            {visible.map((entry) => (
              <button
                key={entry.log_id}
                type="button"
                onClick={() => setSelected(entry)}
                className={[
                  "grid w-full border-b border-border-soft px-3 text-left",
                  "hover:bg-bg-elevated transition-colors duration-[80ms]",
                  "last:border-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--focus-ring)]",
                ].join(" ")}
                style={{
                  gridTemplateColumns: "160px 180px 160px 120px 1fr",
                  height: 32,
                  alignItems: "center",
                }}
              >
                {/* Time */}
                <span className="font-mono text-[12px] text-text-muted truncate">
                  {formatDate(entry.created_at)}
                </span>

                {/* Actor */}
                <span className="flex items-center gap-1.5 min-w-0">
                  <span className="truncate text-small text-text-primary max-w-[100px]">
                    {entry.actor_id
                      ? entry.actor_id.length > 14
                        ? `${entry.actor_id.slice(0, 10)}…`
                        : entry.actor_id
                      : "—"}
                  </span>
                  <StatusBadge tone={roleTone(entry.actor_type)}>{entry.actor_type}</StatusBadge>
                </span>

                {/* Action */}
                <span>
                  <StatusBadge tone={actionTone(entry.action)}>{entry.action}</StatusBadge>
                </span>

                {/* Resource type */}
                <span className="text-small text-text-secondary truncate">
                  {entry.resource_type ?? "—"}
                </span>

                {/* Resource ID / Citizen */}
                <span className="flex items-center gap-2">
                  {entry.resource_id ? (
                    <IDPill id={entry.resource_id} />
                  ) : (
                    <span className="text-text-muted text-small">—</span>
                  )}
                  {entry.resource_type === "conversations" && entry.actor_id && (
                    <span className="font-mono text-nano text-text-muted">
                      {entry.actor_id.slice(0, 8)}…
                    </span>
                  )}
                  {entry.purpose && (
                    <span className="text-nano text-text-muted italic truncate max-w-[200px]">
                      {entry.purpose}
                    </span>
                  )}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* JSONB modal */}
      <JsonModal entry={selected} open={selected !== null} onClose={() => setSelected(null)} />
    </Shell>
  );
}
