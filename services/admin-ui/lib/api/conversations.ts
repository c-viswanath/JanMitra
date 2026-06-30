/**
 * Typed clients for the orchestrator's conversations API.
 * Server-side functions require a token; client-side goes through the BFF proxy.
 */

/** Mirrors ConversationListItem from services/orchestrator/router.py */
export interface ConversationSummary {
  conversation_id: string;
  citizen_id: string | null;
  /** citizen_name is not returned by the backend; kept optional for display helpers. */
  citizen_name?: string | null;
  channel: "voice" | "whatsapp" | "sms" | "web";
  language_detected: string | null;
  started_at: string;
  ended_at: string | null;
  total_tokens: number | null;
  total_cost_inr: string | null;
  last_message_at: string | null;
  tool_count: number;
  /** Derived outcome: 'filed'|'open'|'blocked'|'handed-off'|'resolved'|'failed'|'ended' */
  outcome: string;
}

/** Mirrors ConversationListResponse from services/orchestrator/router.py */
export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
}

/** Mirrors AgentActionSummary from services/orchestrator/router.py */
export interface AgentActionSummary {
  action_id: string;
  tool_name: string;
  status: string;
  latency_ms: number | null;
  created_at: string;
}

/** Mirrors ConversationDetailResponse from services/orchestrator/router.py */
export interface ConversationDetail {
  conversation_id: string;
  channel: string;
  language_detected: string | null;
  started_at: string;
  ended_at: string | null;
  total_tokens: number | null;
  total_cost_inr: string | null;
  recent_actions: AgentActionSummary[];
  /** citizen_id / citizen_name not in backend response; carried forward from summary if available. */
  citizen_id?: string | null;
  citizen_name?: string | null;
  // TODO: backend does not yet emit full turn transcript; wire when Phase 6 adds it.
  turns?: ConversationTurn[];
  // TODO: backend does not yet emit guardrail_flags in this response.
  guardrail_flags?: string[];
}

/** Represents one turn in the SSE stream (not the detail endpoint). */
export interface ConversationTurn {
  role: "user" | "assistant" | "tool";
  content: string;
  tool_name: string | null;
  tool_input: Record<string, unknown> | null;
  tool_output: Record<string, unknown> | null;
  latency_ms: number | null;
  created_at: string;
}

export interface ListConversationsParams {
  district?: string;
  block?: string;
  channel?: string;
  /** 'open' | 'ended' | 'all' — matches backend Query pattern */
  status?: string;
  language?: string;
  from_ts?: string;
  to_ts?: string;
  limit?: number;
  offset?: number;
}

/**
 * Server-side: list conversations with filters.
 * Returns paginated ConversationListResponse (items + total + limit + offset).
 */
export async function listConversations(
  params: ListConversationsParams,
  token: string
): Promise<ConversationListResponse> {
  const { getAuthedJson } = await import("@/lib/api/client");
  const qs = new URLSearchParams(
    Object.entries(params)
      .filter(([, v]) => v != null && v !== "")
      .map(([k, v]) => [k, String(v)])
  ).toString();
  return getAuthedJson<ConversationListResponse>(
    "orchestrator",
    `/conversations${qs ? `?${qs}` : ""}`,
    token
  );
}

/**
 * Server-side: get a single conversation with full transcript.
 */
/** Raw transcript turn as the backend persists it (messages table). */
interface BackendTurn {
  turn_no: number;
  role: "citizen" | "agent" | "system" | "tool";
  content: string;
  created_at: string;
}

export async function getConversation(id: string, token: string): Promise<ConversationDetail> {
  const { getAuthedJson } = await import("@/lib/api/client");
  const raw = await getAuthedJson<Omit<ConversationDetail, "turns"> & { turns?: BackendTurn[] }>(
    "orchestrator",
    `/conversations/${id}`,
    token
  );
  // Normalize persisted-transcript roles (citizen/agent) to the timeline's
  // user/assistant vocabulary so <TranscriptTimeline> renders them correctly.
  const turns: ConversationTurn[] = (raw.turns ?? []).map((t) => ({
    role: t.role === "citizen" ? "user" : t.role === "agent" ? "assistant" : "tool",
    content: t.content,
    tool_name: null,
    tool_input: null,
    tool_output: null,
    latency_ms: null,
    created_at: t.created_at,
  }));
  return { ...raw, turns };
}

/**
 * Client-side: subscribe to SSE events for a live conversation.
 * Returns a cleanup function.
 */
export function streamConversation(
  id: string,
  onEvent: (event: ConversationTurn) => void,
  onError?: (e: Event) => void
): () => void {
  if (typeof EventSource === "undefined") return () => undefined;
  const source = new EventSource(`/api/proxy/orchestrator/conversations/${id}/stream`);
  source.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data as string) as ConversationTurn;
      onEvent(data);
    } catch {
      // ignore malformed events
    }
  };
  if (onError) source.onerror = onError;
  return () => source.close();
}
