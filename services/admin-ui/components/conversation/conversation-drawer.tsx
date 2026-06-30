"use client";

import { ConsentGate } from "@/components/consent-gate/consent-gate";
import { IDPill } from "@/components/status/id-pill";
import { StatusBadge } from "@/components/status/status-badge";
import { DrawerBody, DrawerHeader, DrawerTitle } from "@/components/ui/drawer";
import type {
  ConversationDetail,
  ConversationSummary,
  ConversationTurn,
} from "@/lib/api/conversations";
import { cn } from "@/lib/utils/cn";
import { formatDuration, formatINR, redactPhone } from "@/lib/utils/format";
import { Headphones } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { TranscriptTimeline } from "./transcript-timeline";
import { useConversationStream } from "./use-conversation-stream";

// ── Section label ──────────────────────────────────────────────────────────────

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <p className="text-h3 text-text-muted mb-2 mt-4 first:mt-0">{children}</p>;
}

// ── Metadata row ───────────────────────────────────────────────────────────────

function MetaRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 border-b border-border-soft last:border-b-0">
      <span className="text-small text-text-muted shrink-0">{label}</span>
      <span className="text-small text-text-primary text-right">{children}</span>
    </div>
  );
}

// ── Tone map ───────────────────────────────────────────────────────────────────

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

// ── Conversation drawer ────────────────────────────────────────────────────────

type ConvProp = ConversationSummary | ConversationDetail;

function isDetail(c: ConvProp): c is ConversationDetail {
  // ConversationDetail has recent_actions; ConversationSummary has outcome.
  return "recent_actions" in c;
}

interface ConversationDrawerProps {
  /**
   * When rendered in a Drawer (via conversations-client) pass summary;
   * the drawer itself will fetch the full detail + stream.
   * When rendered inline (the [id] page) pass the pre-fetched detail.
   */
  conversation: ConvProp;
  onClose?: () => void;
  /** true = no Drawer chrome, just the body content */
  inline?: boolean;
}

export function ConversationDrawer({
  conversation,
  onClose: _onClose,
  inline = false,
}: ConversationDrawerProps) {
  const conv = conversation;
  const isVoice = conv.channel === "voice";

  // Full detail (turns) — either passed in or lazily fetched
  const [detail, setDetail] = useState<ConversationDetail | null>(isDetail(conv) ? conv : null);
  const [loadingDetail, setLoadingDetail] = useState(!isDetail(conv));
  const [streamTurns, setStreamTurns] = useState<ConversationTurn[]>([]);

  // Fetch full detail when opened with a summary
  useEffect(() => {
    if (isDetail(conv)) {
      setDetail(conv);
      setLoadingDetail(false);
      return;
    }
    setLoadingDetail(true);
    fetch(`/api/proxy/orchestrator/conversations/${conv.conversation_id}`, {
      credentials: "include",
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setDetail(data as ConversationDetail);
      })
      .catch(() => null)
      .finally(() => setLoadingDetail(false));
  }, [conv]);

  // SSE live streaming — only for open conversations
  const handleStreamEvent = useCallback((turn: ConversationTurn) => {
    setStreamTurns((prev) => [...prev, turn]);
  }, []);

  // 'outcome' is on ConversationSummary; ConversationDetail may not have it — treat 'open' as no ended_at.
  const isOpen = "outcome" in conv ? conv.outcome === "open" : conv.ended_at == null;
  useConversationStream(isOpen ? conv.conversation_id : null, {
    enabled: true,
    onEvent: handleStreamEvent,
  });

  // Combine initial turns with stream turns
  const allTurns: ConversationTurn[] = [...(detail?.turns ?? []), ...streamTurns];

  // Duration
  const durationMs = conv.ended_at
    ? new Date(conv.ended_at).getTime() - new Date(conv.started_at).getTime()
    : Date.now() - new Date(conv.started_at).getTime();

  // Guardrail summary
  const guardrailFlags = detail?.guardrail_flags ?? [];
  const guardrailSummary =
    guardrailFlags.length === 0 ? "None triggered" : guardrailFlags.join(", ");

  // ── Citizen phone — redacted by default ───────────────────────────────────
  // We show ConsentGate only when citizen_id is present.
  // citizen_name may include a masked phone from the backend.
  const citizenId = conv.citizen_id;
  const citizenDisplay = conv.citizen_name ?? (citizenId ? null : "anonymous");

  const body = (
    <>
      {/* ── Citizen + context ── */}
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2 flex-wrap">
          {citizenDisplay && citizenId ? (
            <ConsentGate
              citizenId={citizenId}
              field="name"
              purpose="officer_lookup"
              maskedValue={citizenDisplay}
              className="text-body font-medium"
            />
          ) : citizenId ? (
            <IDPill id={citizenId} />
          ) : (
            <span className="text-body text-text-muted">anonymous</span>
          )}

          {/* Phone — always via ConsentGate */}
          {citizenId && (
            <ConsentGate
              citizenId={citizenId}
              field="phone"
              purpose="officer_lookup"
              maskedValue={redactPhone("+91 0000000000")}
            />
          )}
        </div>

        <div className="flex items-center gap-1 text-small text-text-secondary">
          <span>{CHANNEL_LABELS[conv.channel] ?? conv.channel}</span>
          <span className="text-text-muted">·</span>
          <span>
            {LANG_LABELS[conv.language_detected ?? ""] ?? conv.language_detected ?? "Unknown"}
          </span>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-small text-text-muted">
            Started{" "}
            {new Date(conv.started_at).toLocaleTimeString("en-IN", {
              hour: "2-digit",
              minute: "2-digit",
              second: "2-digit",
              hour12: false,
            })}
          </span>
          <span className="text-text-muted text-small">·</span>
          <span className="text-small text-text-muted">{formatDuration(durationMs)}</span>
          {"outcome" in conv && conv.outcome ? (
            <StatusBadge tone={statusTone(conv.outcome)}>{conv.outcome}</StatusBadge>
          ) : null}
        </div>
      </div>

      {/* ── Transcript ── */}
      <div>
        <SectionLabel>Transcript</SectionLabel>
        {loadingDetail ? (
          <div className="flex flex-col gap-3">
            {Array.from({ length: 4 }, (_, i) => (
              <div
                // biome-ignore lint/suspicious/noArrayIndexKey: anonymous skeleton rows have no stable id
                key={`skel-${i}`}
                className={cn(
                  "h-10 rounded-md bg-bg-surface animate-skeleton-pulse",
                  i % 2 === 0 ? "w-4/5 self-end" : "w-3/4"
                )}
              />
            ))}
          </div>
        ) : (
          <TranscriptTimeline messages={allTurns} isOpen={isOpen} />
        )}
      </div>

      {/* ── Metadata ── */}
      <div>
        <SectionLabel>Metadata</SectionLabel>
        <div className="rounded-md border border-border overflow-hidden">
          <MetaRow label="Total tokens">
            <span className="font-mono text-[12px]">
              {allTurns.reduce((acc, t) => acc + (t.content?.length ?? 0), 0).toLocaleString()}{" "}
              chars
            </span>
          </MetaRow>
          <MetaRow label="Cost">
            <span className="font-mono text-[12px]">
              {conv.total_cost_inr != null
                ? formatINR(Number.parseFloat(conv.total_cost_inr))
                : "—"}
            </span>
          </MetaRow>
          <MetaRow label="Model">
            <span className="font-mono text-[12px] text-text-secondary">claude-sonnet-4-6</span>
          </MetaRow>
          <MetaRow label="Guardrails">
            <span
              className={cn(
                "text-small",
                guardrailFlags.length > 0 ? "text-status-error" : "text-text-muted"
              )}
            >
              {guardrailSummary}
            </span>
          </MetaRow>
          <MetaRow label="Tools called">
            {"tool_count" in conv ? conv.tool_count : allTurns.length}
          </MetaRow>
        </div>
      </div>

      {/* ── Voice recording ── */}
      {isVoice && (
        <div className="pt-2">
          <button
            type="button"
            onClick={() => {
              // Fetch recording with audit_log side-effect via BFF proxy
              window.open(
                `/api/proxy/voice/recordings/${conv.conversation_id}`,
                "_blank",
                "noopener"
              );
            }}
            className={cn(
              "inline-flex items-center gap-2 rounded-md border border-border px-3 py-2",
              "text-small text-text-secondary",
              "hover:border-accent hover:text-accent transition-colors duration-[80ms]",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]"
            )}
          >
            <Headphones size={14} aria-hidden />
            Listen to recording
          </button>
        </div>
      )}
    </>
  );

  // Inline mode (used in /conversations/[id] page — no drawer chrome needed)
  if (inline) {
    return (
      <div className="flex flex-col gap-6 max-w-[720px]">
        <div className="flex items-center gap-3">
          <IDPill id={conv.conversation_id} />
        </div>
        {body}
      </div>
    );
  }

  // Drawer mode
  return (
    <>
      <DrawerHeader>
        <IDPill id={conv.conversation_id} />
        <DrawerTitle className="sr-only">Conversation {conv.conversation_id}</DrawerTitle>
        {/* DrawerHeader renders the close button automatically */}
      </DrawerHeader>
      <DrawerBody className="flex flex-col gap-4">{body}</DrawerBody>
    </>
  );
}
