"use client";

export interface CounterState {
  turns: number;
  costInr: number;
  latencyMs: number | null;
}

interface ConversationCountersProps {
  state: CounterState;
}

export function ConversationCounters({ state }: ConversationCountersProps) {
  const latencyText = state.latencyMs !== null ? `${(state.latencyMs / 1000).toFixed(1)}s` : "—";

  return (
    <div
      className="flex items-center gap-4 px-4 py-2 border-t border-border bg-bg-surface"
      aria-live="polite"
      aria-label="Conversation statistics"
    >
      <CounterPill label="Turns" value={String(state.turns)} />
      <span className="text-text-muted text-small select-none" aria-hidden>
        ·
      </span>
      <CounterPill
        label="Cost"
        value={state.costInr > 0 ? `₹${state.costInr.toFixed(2)}` : "₹0.00"}
      />
      <span className="text-text-muted text-small select-none" aria-hidden>
        ·
      </span>
      <CounterPill label="Latency" value={latencyText} />
    </div>
  );
}

function CounterPill({ label, value }: { label: string; value: string }) {
  return (
    <span className="flex items-baseline gap-1.5">
      <span className="text-small text-text-muted">{label}:</span>
      <span className="text-small font-medium text-text-primary font-mono">{value}</span>
    </span>
  );
}
