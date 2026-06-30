/**
 * Typed clients for the grievance service API.
 */

export interface GrievanceSummary {
  grievance_id: string;
  tracking_no: string;
  citizen_id: string | null;
  category_id: string | null;
  department_id: string | null;
  title: string | null;
  description: string | null;
  description_en: string | null;
  status: "filed" | "acknowledged" | "in_progress" | "resolved" | "closed" | "escalated";
  priority: "low" | "normal" | "high" | "urgent";
  filed_at: string;
  resolved_at: string | null;
  resolution_notes: string | null;
  assigned_to: string | null;
  conversation_id: string | null;
}

export interface GrievanceDetail extends GrievanceSummary {
  events: GrievanceEvent[];
  sla_policy?: {
    response_hours: number;
    resolution_hours: number;
  };
}

export interface GrievanceEvent {
  event_id: string;
  event_type: string;
  actor_type: string;
  actor_id: string | null;
  notes: string | null;
  created_at: string;
}

export interface ListGrievancesParams {
  status?: string;
  dept?: string;
  assigned_to?: string;
  limit?: number;
  offset?: number;
}

export interface RespondGrievanceBody {
  notes: string;
  notify_citizen?: boolean;
}

export interface EscalateGrievanceBody {
  reason: string;
  escalate_to_dept?: string;
}

export interface ResolveGrievanceBody {
  resolution_notes: string;
}

export async function listGrievances(
  params: ListGrievancesParams,
  token: string
): Promise<GrievanceSummary[]> {
  const { getAuthedJson } = await import("@/lib/api/client");
  const qs = new URLSearchParams(
    Object.entries(params)
      .filter(([, v]) => v != null && v !== "")
      .map(([k, v]) => [k, String(v)])
  ).toString();
  // Backend returns a paginated envelope {items, total, limit, offset}; unwrap items.
  const res = await getAuthedJson<{ items: GrievanceSummary[] } | GrievanceSummary[]>(
    "grievance",
    `/grievances${qs ? `?${qs}` : ""}`,
    token
  );
  return Array.isArray(res) ? res : (res.items ?? []);
}

export async function getGrievance(id: string, token: string): Promise<GrievanceDetail> {
  const { getAuthedJson } = await import("@/lib/api/client");
  return getAuthedJson<GrievanceDetail>("grievance", `/grievances/${id}`, token);
}

export async function respondToGrievance(
  id: string,
  body: RespondGrievanceBody,
  token: string
): Promise<GrievanceDetail> {
  const { postAuthedJson } = await import("@/lib/api/client");
  return postAuthedJson<GrievanceDetail>("grievance", `/grievances/${id}/respond`, token, body);
}

export async function escalateGrievance(
  id: string,
  body: EscalateGrievanceBody,
  token: string
): Promise<GrievanceDetail> {
  const { postAuthedJson } = await import("@/lib/api/client");
  return postAuthedJson<GrievanceDetail>("grievance", `/grievances/${id}/escalate`, token, body);
}

export async function resolveGrievance(
  id: string,
  body: ResolveGrievanceBody,
  token: string
): Promise<GrievanceDetail> {
  const { postAuthedJson } = await import("@/lib/api/client");
  return postAuthedJson<GrievanceDetail>("grievance", `/grievances/${id}/resolve`, token, body);
}

// ---------------------------------------------------------------------------
// Officer summary (stat-card deltas)
// ---------------------------------------------------------------------------

export interface StatDelta {
  current: number;
  delta_24h: number;
}

export interface OfficerSummary {
  awaiting_reply: StatDelta;
  sla_breaches: StatDelta;
  filed_today: StatDelta;
}

export async function getOfficerSummary(
  token: string,
  officerId?: string | null
): Promise<OfficerSummary> {
  const { getAuthedJson } = await import("@/lib/api/client");
  const qs = officerId ? `?officer_id=${encodeURIComponent(officerId)}` : "";
  return getAuthedJson<OfficerSummary>("grievance", `/stats/officer-summary${qs}`, token);
}
