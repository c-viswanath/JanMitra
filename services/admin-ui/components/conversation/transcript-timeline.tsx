"use client";

import { EmptyState } from "@/components/empty-state/empty-state";
import type { ConversationTurn } from "@/lib/api/conversations";
import { cn } from "@/lib/utils/cn";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  MessageSquareOff,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

// ── Tool-call card ─────────────────────────────────────────────────────────────

interface ToolCallCardProps {
  turn: ConversationTurn;
}

function ToolCallCard({ turn }: ToolCallCardProps) {
  const [expanded, setExpanded] = useState(false);
  const isOk = turn.tool_output != null;
  const isPending = turn.tool_output == null && turn.tool_input != null;

  return (
    <div className="my-2 rounded-md border border-border-soft bg-bg-surface overflow-hidden">
      {/* Collapsed header */}
      <button
        type="button"
        onClick={() => setExpanded((p) => !p)}
        className={cn(
          "w-full flex items-center gap-2 px-3 py-2 text-left",
          "hover:bg-bg-elevated transition-colors duration-[80ms]"
        )}
        aria-expanded={expanded}
      >
        {isPending ? (
          <Loader2 size={13} className="text-text-muted animate-spin shrink-0" aria-hidden />
        ) : isOk ? (
          <CheckCircle2 size={13} className="text-status-ok shrink-0" aria-hidden />
        ) : (
          <XCircle size={13} className="text-status-error shrink-0" aria-hidden />
        )}

        <span className="font-mono text-[12px] text-text-secondary flex-1">
          {turn.tool_name ?? "tool"}
        </span>

        {turn.latency_ms != null && (
          <span className="text-nano text-text-muted font-mono">{turn.latency_ms}ms</span>
        )}

        {expanded ? (
          <ChevronDown size={13} className="text-text-muted shrink-0" aria-hidden />
        ) : (
          <ChevronRight size={13} className="text-text-muted shrink-0" aria-hidden />
        )}
      </button>

      {/* Expanded I/O */}
      {expanded && (
        <div className="border-t border-border-soft divide-y divide-border-soft">
          {turn.tool_input && (
            <div className="px-3 py-2">
              <p className="text-nano font-semibold uppercase tracking-wider text-text-muted mb-1">
                Input
              </p>
              <pre className="font-mono text-nano text-mono-fg bg-mono-bg rounded-sm px-2 py-1.5 overflow-x-auto whitespace-pre-wrap break-all">
                {JSON.stringify(turn.tool_input, null, 2)}
              </pre>
            </div>
          )}
          {turn.tool_output && (
            <div className="px-3 py-2">
              <p className="text-nano font-semibold uppercase tracking-wider text-text-muted mb-1">
                Output
              </p>
              <pre className="font-mono text-nano text-mono-fg bg-mono-bg rounded-sm px-2 py-1.5 overflow-x-auto whitespace-pre-wrap break-all">
                {JSON.stringify(turn.tool_output, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Message bubble ─────────────────────────────────────────────────────────────

interface BubbleProps {
  turn: ConversationTurn;
}

function MessageBubble({ turn }: BubbleProps) {
  const isUser = turn.role === "user";
  const time = new Date(turn.created_at).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });

  return (
    <div className={cn("flex", isUser ? "justify-end" : "justify-start")}>
      <div
        className={cn("flex flex-col gap-0.5 max-w-[85%]", isUser ? "items-end" : "items-start")}
      >
        <div
          className={cn(
            "rounded-md px-3 py-2 text-small",
            isUser
              ? "bg-bg-surface text-text-primary"
              : "border-l-2 border-accent bg-bg-surface text-text-primary"
          )}
        >
          {turn.content}
        </div>
        <span className="text-nano text-text-muted font-mono">{time}</span>
      </div>
    </div>
  );
}

// ── Audit-event row ────────────────────────────────────────────────────────────

interface AuditRowProps {
  content: string;
  time: string;
}

function AuditRow({ content, time }: AuditRowProps) {
  return (
    <div className="flex items-center gap-2 py-1">
      <span className="font-mono text-nano text-text-muted whitespace-nowrap">{time}</span>
      <span className="text-nano text-text-muted">{content}</span>
    </div>
  );
}

// ── Main timeline ──────────────────────────────────────────────────────────────

interface TranscriptTimelineProps {
  messages: ConversationTurn[];
  isOpen?: boolean;
}

export function TranscriptTimeline({ messages, isOpen = false }: TranscriptTimelineProps) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const isPinnedRef = useRef(true);

  // Pin-to-bottom logic: only pin if user is near bottom
  const handleScroll = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    isPinnedRef.current = distanceFromBottom < 64;
  }, []);

  // Auto-scroll to bottom on first render and on new messages if pinned
  // biome-ignore lint/correctness/useExhaustiveDependencies: isPinnedRef and bottomRef are stable refs
  useEffect(() => {
    if (isPinnedRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages]);

  if (messages.length === 0) {
    return (
      <EmptyState
        icon={MessageSquareOff}
        title="No turns yet"
        description={
          isOpen
            ? "Waiting for the citizen's first utterance."
            : "This conversation has no recorded turns."
        }
        className="py-12"
      />
    );
  }

  return (
    <div ref={containerRef} onScroll={handleScroll} className="flex flex-col gap-3 overflow-y-auto">
      {messages.map((turn, idx) => {
        // Guard key: use created_at + index as fallback (no stable ID on turns)
        const key = `${turn.created_at}-${idx}-${turn.role}`;

        if (turn.role === "tool") {
          return <ToolCallCard key={key} turn={turn} />;
        }

        // Heuristic: content starting with "guard." or "audit." is an audit event.
        // SSE-streamed events may arrive without a content field — default to "".
        const content = turn.content ?? "";
        if (content.startsWith("guard.") || content.startsWith("audit.")) {
          const time = new Date(turn.created_at).toLocaleTimeString("en-IN", {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            hour12: false,
          });
          return <AuditRow key={key} content={content} time={time} />;
        }

        return <MessageBubble key={key} turn={turn} />;
      })}
      <div ref={bottomRef} />
    </div>
  );
}
