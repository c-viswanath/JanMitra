"use client";

import { cn } from "@/lib/utils/cn";
import { HelpCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export type TimelineEventKind = "user.audio" | "transcribe" | "plan" | "tool" | "respond" | "error";

export interface TimelineEvent {
  id: string;
  kind: TimelineEventKind;
  timestamp: string; // HH:MM:SS
  label: string;
  detail: string;
  latencyMs?: number;
}

interface AgentTimelineProps {
  events: TimelineEvent[];
  conversationId: string | null;
  onNewEvent?: (event: TimelineEvent) => void;
}

const TOOL_EXPLANATIONS: Record<string, string> = {
  search_schemes:
    "search_schemes queries the Odisha government scheme catalogue across all 6 flagship programs. The model uses the citizen's mention of a scheme name or topic to scope the search.",
  check_eligibility:
    "check_eligibility evaluates the citizen against the scheme's eligibility rules using their profile data from the Social Registry. No PII leaves the backend — only a boolean result is returned.",
  file_grievance:
    "file_grievance submits a formal complaint to the e-Abhijoga grievance portal via the grievance service. It generates a GRIV-YYYYMMDD-XXXXXX tracking number that is read back to the citizen.",
  check_disbursement_status:
    "check_disbursement_status queries the SPAR financial address registry for the citizen's latest disbursement state — whether it was processed, the amount, and the date.",
};

function getExplanation(label: string): string | null {
  for (const [key, explanation] of Object.entries(TOOL_EXPLANATIONS)) {
    if (label.toLowerCase().includes(key)) return explanation;
  }
  return null;
}

const KIND_LABEL: Record<TimelineEventKind, string> = {
  "user.audio": "audio",
  transcribe: "transcribe",
  plan: "plan",
  tool: "tool",
  respond: "respond",
  error: "error",
};

const KIND_COLOR: Record<TimelineEventKind, string> = {
  "user.audio": "text-text-muted",
  transcribe: "text-status-info",
  plan: "text-text-secondary",
  tool: "text-status-warn",
  respond: "text-status-ok",
  error: "text-status-error",
};

function ExplainPopover({ explanation }: { explanation: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  return (
    <div className="relative inline-block" ref={ref}>
      <button
        type="button"
        aria-label="Explain this tool call"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "ml-1.5 inline-flex items-center text-text-muted hover:text-text-secondary",
          "transition-colors duration-[80ms] focus-visible:outline-none focus-visible:ring-2",
          "focus-visible:ring-[var(--focus-ring)] rounded-sm"
        )}
      >
        <HelpCircle size={12} aria-hidden />
      </button>
      {open && (
        <div
          role="tooltip"
          className={cn(
            "absolute right-0 top-6 z-50 w-64 rounded-md border border-border bg-bg-elevated p-3",
            "text-[12px] text-text-secondary leading-relaxed",
            "animate-in fade-in-0 zoom-in-95 duration-[150ms]"
          )}
        >
          {explanation}
        </div>
      )}
    </div>
  );
}

function TimelineRow({ event }: { event: TimelineEvent }) {
  const explanation = event.kind === "tool" ? getExplanation(event.label) : null;

  return (
    <div className="flex gap-3 py-2 border-b border-border-soft last:border-0 animate-[row-appear_120ms_ease-out]">
      {/* Timestamp */}
      <span className="shrink-0 text-text-muted font-mono text-nano pt-0.5 w-[56px] tabular-nums">
        {event.timestamp}
      </span>

      {/* Content */}
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-1 flex-wrap">
          <span
            className={cn(
              "text-nano font-semibold uppercase tracking-wider shrink-0",
              KIND_COLOR[event.kind]
            )}
          >
            {KIND_LABEL[event.kind]}
          </span>
          <span className="text-text-primary text-[13px] truncate">{event.label}</span>
          {event.latencyMs !== undefined && (
            <span className="text-text-muted text-nano shrink-0">· {event.latencyMs}ms</span>
          )}
          {explanation && <ExplainPopover explanation={explanation} />}
        </div>
        <p className="text-text-secondary text-[12px] mt-0.5 leading-relaxed line-clamp-2">
          {event.detail}
        </p>
      </div>
    </div>
  );
}

export function AgentTimeline({ events, conversationId }: AgentTimelineProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom on new events — events.length is the actual dep
  // biome-ignore lint/correctness/useExhaustiveDependencies: bottomRef.current is intentionally not a dep
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events]);

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border shrink-0">
        <h2 className="text-h3 text-text-secondary tracking-widest uppercase">Agent Timeline</h2>
        {conversationId && (
          <p className="text-nano text-text-muted font-mono mt-0.5 truncate">{conversationId}</p>
        )}
      </div>

      {/* Events */}
      <div className="flex-1 overflow-y-auto px-4 py-2">
        {events.length === 0 ? (
          <div className="py-8 text-center">
            <p className="text-text-muted text-small">
              Agent events will appear here as the conversation unfolds.
            </p>
          </div>
        ) : (
          <>
            {events.map((event) => (
              <TimelineRow key={event.id} event={event} />
            ))}
          </>
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
