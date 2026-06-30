"use client";

import { ConsentGate } from "@/components/consent-gate/consent-gate";
import { EscalateModal } from "@/components/grievance/escalate-modal";
import { ResolveModal } from "@/components/grievance/resolve-modal";
import { RespondModal } from "@/components/grievance/respond-modal";
import { Skeleton } from "@/components/skeleton/skeleton";
import { SLABar } from "@/components/status/sla-bar";
import { StatusBadge } from "@/components/status/status-badge";
import { Button } from "@/components/ui/button";
import type { GrievanceDetail } from "@/lib/api/grievances";
import { cn } from "@/lib/utils/cn";
import { formatDate } from "@/lib/utils/format";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type GrievanceStatus = GrievanceDetail["status"];

const PIPELINE: { key: GrievanceStatus; label: string }[] = [
  { key: "filed", label: "Open" },
  { key: "in_progress", label: "In progress" },
  { key: "resolved", label: "Resolved" },
  { key: "closed", label: "Closed" },
];

// Ordinal position in the pipeline (escalated maps to in_progress visually)
function pipelineIndex(status: GrievanceStatus): number {
  if (status === "acknowledged") return 0;
  if (status === "escalated") return 1;
  const idx = PIPELINE.findIndex((s) => s.key === status);
  return idx === -1 ? 0 : idx;
}

interface Props {
  grievanceId: string;
  onClose?: () => void;
  /** When true, renders as a full-page element rather than an overlay */
  standalone?: boolean;
  /** Pre-fetched token. Only needed in Client Component usage. */
  officerToken?: string;
}

type ModalType = "respond" | "escalate" | "resolve" | null;

export function GrievanceDrawer({ grievanceId, onClose, standalone = false, officerToken }: Props) {
  const [grievance, setGrievance] = useState<GrievanceDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeModal, setActiveModal] = useState<ModalType>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (!grievanceId) return;
    setLoading(true);
    setError(null);
    // Fetch via the BFF proxy (no token needed client-side — cookie is forwarded)
    fetch(`/api/proxy/grievance/grievances/${grievanceId}`, {
      headers: officerToken ? { Authorization: `Bearer ${officerToken}` } : {},
    })
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json() as Promise<GrievanceDetail>;
      })
      .then(setGrievance)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [grievanceId, officerToken]);

  // Keyboard: ESC closes
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && activeModal === null) {
        onClose?.();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, activeModal]);

  // Focus the close button on mount
  useEffect(() => {
    closeRef.current?.focus();
  }, []);

  function handleActionDone(updated: GrievanceDetail) {
    setGrievance(updated);
    setActiveModal(null);
  }

  const drawerClass = cn(
    "flex flex-col bg-bg-elevated border-l border-border",
    standalone ? "w-full h-full" : "fixed right-0 top-0 h-full z-40 w-[480px] shadow-none",
    "overflow-hidden"
  );

  return (
    <>
      {/* Backdrop (non-standalone only) */}
      {!standalone && (
        // biome-ignore lint/a11y/useKeyWithClickEvents: backdrop click is supplemental; ESC is primary
        <div className="fixed inset-0 z-30 bg-black/40" onClick={onClose} aria-hidden="true" />
      )}

      <dialog
        ref={drawerRef}
        aria-label={grievance ? (grievance.title ?? "Grievance detail") : "Loading grievance"}
        className={drawerClass}
        style={{ animationDuration: "200ms" }}
        open
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <div className="flex items-center gap-2 min-w-0">
            {grievance ? (
              <span className="font-mono text-[12px] text-text-muted truncate">
                {grievance.tracking_no}
              </span>
            ) : (
              <Skeleton className="h-4 w-36" />
            )}
          </div>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            className={cn(
              "rounded-sm p-1 text-text-muted",
              "hover:text-text-primary hover:bg-bg-surface",
              "transition-colors duration-[80ms]",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]"
            )}
          >
            <X size={16} />
          </button>
        </div>

        {/* Scrollable content */}
        <div className="flex-1 overflow-y-auto px-4 py-4 space-y-5">
          {loading && <DrawerSkeleton />}
          {error && <p className="text-small text-status-error">Failed to load: {error}</p>}
          {grievance && !loading && (
            <>
              {/* Title + meta */}
              <div className="space-y-1">
                <h2 className="text-h2 text-text-primary font-semibold leading-snug">
                  {grievance.title ?? "Untitled grievance"}
                </h2>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-small text-text-secondary">
                  <span>
                    Filed{" "}
                    <span className="text-text-primary">{formatDate(grievance.filed_at)}</span>
                  </span>
                  {grievance.department_id && (
                    <span className="font-mono text-nano uppercase tracking-wide text-text-muted">
                      {grievance.department_id}
                    </span>
                  )}
                </div>
                {/* Filed-by with consent gate on name */}
                {grievance.citizen_id && (
                  <div className="text-small text-text-secondary">
                    Filed by{" "}
                    <ConsentGate
                      citizenId={grievance.citizen_id}
                      field="phone"
                      purpose="officer_grievance_review"
                      maskedValue="+91 ●●●● ●●●●●●"
                    />
                  </div>
                )}
              </div>

              {/* Status pipeline */}
              <section aria-label="Status pipeline">
                <p className="mb-2 text-nano font-semibold uppercase tracking-wider text-text-muted">
                  Status
                </p>
                <div className="flex items-center gap-1">
                  {PIPELINE.map((step, idx) => {
                    const currentIdx = pipelineIndex(grievance.status);
                    const isActive = idx === currentIdx;
                    const isPast = idx < currentIdx;
                    return (
                      <div key={step.key} className="flex items-center gap-1">
                        <div className="flex items-center gap-1">
                          <div
                            className={cn(
                              "h-2 w-2 rounded-full",
                              isActive && "bg-accent",
                              isPast && "bg-status-ok",
                              !isActive && !isPast && "bg-border"
                            )}
                            aria-hidden
                          />
                          <span
                            className={cn(
                              "text-nano",
                              isActive && "text-accent font-semibold",
                              isPast && "text-status-ok",
                              !isActive && !isPast && "text-text-muted"
                            )}
                          >
                            {step.label}
                          </span>
                        </div>
                        {idx < PIPELINE.length - 1 && (
                          <span className="text-text-muted mx-0.5">→</span>
                        )}
                      </div>
                    );
                  })}
                </div>
                {grievance.status === "escalated" && (
                  <StatusBadge tone="warn" className="mt-2">
                    Escalated
                  </StatusBadge>
                )}
              </section>

              {/* SLA bar */}
              {grievance.status !== "resolved" && grievance.status !== "closed" && (
                <section aria-label="SLA">
                  <p className="mb-2 text-nano font-semibold uppercase tracking-wider text-text-muted">
                    SLA
                  </p>
                  {grievance.sla_policy ? (
                    <SLABar
                      deadline={
                        new Date(
                          new Date(grievance.filed_at).getTime() +
                            grievance.sla_policy.resolution_hours * 3600 * 1000
                        )
                      }
                      fromTime={new Date(grievance.filed_at)}
                    />
                  ) : (
                    <SLABar
                      deadline={new Date(new Date(grievance.filed_at).getTime() + 48 * 3600 * 1000)}
                      fromTime={new Date(grievance.filed_at)}
                    />
                  )}
                </section>
              )}

              {/* Description */}
              {(grievance.description || grievance.description_en) && (
                <section aria-label="Description">
                  <p className="mb-2 text-nano font-semibold uppercase tracking-wider text-text-muted">
                    Description
                  </p>
                  {grievance.description && (
                    <p className="text-small text-text-primary leading-relaxed mb-1">
                      {grievance.description}
                    </p>
                  )}
                  {grievance.description_en &&
                    grievance.description !== grievance.description_en && (
                      <p className="text-small text-text-secondary italic leading-relaxed">
                        EN: &ldquo;{grievance.description_en}&rdquo;
                      </p>
                    )}
                </section>
              )}

              {/* Events timeline */}
              {grievance.events && grievance.events.length > 0 && (
                <section aria-label="Events">
                  <p className="mb-3 text-nano font-semibold uppercase tracking-wider text-text-muted">
                    Events
                  </p>
                  <ol className="space-y-3">
                    {grievance.events.map((ev) => (
                      <li key={ev.event_id} className="flex gap-3">
                        <div className="flex flex-col items-center">
                          <div
                            className="h-2 w-2 rounded-full bg-border mt-1 shrink-0"
                            aria-hidden
                          />
                          <div className="w-px flex-1 bg-border-soft mt-1" aria-hidden />
                        </div>
                        <div className="pb-3 min-w-0">
                          <div className="flex items-center gap-2 mb-0.5">
                            <span className="font-mono text-nano text-text-muted">
                              {formatDate(ev.created_at)}
                            </span>
                            <span className="text-nano text-text-secondary font-medium">
                              {ev.event_type}
                            </span>
                            <span className="text-nano text-text-muted">{ev.actor_type}</span>
                          </div>
                          {ev.notes && (
                            <p className="text-small text-text-primary leading-snug">{ev.notes}</p>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>
              )}
            </>
          )}
        </div>

        {/* Actions footer */}
        {grievance && !loading && (
          <div className="border-t border-border px-4 py-3">
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setActiveModal("respond")}
                disabled={grievance.status === "resolved" || grievance.status === "closed"}
              >
                Reply
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setActiveModal("escalate")}
                disabled={
                  grievance.status === "resolved" ||
                  grievance.status === "closed" ||
                  grievance.status === "escalated"
                }
              >
                Escalate
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => setActiveModal("resolve")}
                disabled={grievance.status === "resolved" || grievance.status === "closed"}
              >
                Resolve
              </Button>
            </div>
          </div>
        )}
      </dialog>

      {/* Action modals — rendered outside the drawer to avoid nesting issues */}
      {grievance && activeModal === "respond" && (
        <RespondModal
          grievanceId={grievance.grievance_id}
          officerToken={officerToken}
          onClose={() => setActiveModal(null)}
          onSuccess={handleActionDone}
        />
      )}
      {grievance && activeModal === "escalate" && (
        <EscalateModal
          grievanceId={grievance.grievance_id}
          officerToken={officerToken}
          onClose={() => setActiveModal(null)}
          onSuccess={handleActionDone}
        />
      )}
      {grievance && activeModal === "resolve" && (
        <ResolveModal
          grievanceId={grievance.grievance_id}
          officerToken={officerToken}
          onClose={() => setActiveModal(null)}
          onSuccess={handleActionDone}
        />
      )}
    </>
  );
}

function DrawerSkeleton() {
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <Skeleton className="h-6 w-3/4" />
        <Skeleton className="h-4 w-1/2" />
      </div>
      <Skeleton className="h-12 w-full" />
      <Skeleton className="h-8 w-full" />
      <div className="space-y-2">
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-2/3" />
      </div>
      <div className="space-y-2">
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-4 w-3/4" />
      </div>
    </div>
  );
}
