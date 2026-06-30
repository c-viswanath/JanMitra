/**
 * Typed client for the audit service API.
 */

export interface AuditEntry {
  log_id: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  purpose: string | null;
  consent_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AuditFeedParams {
  from?: string;
  to?: string;
  actor?: string;
  action?: string;
  resource_type?: string;
  limit?: number;
  offset?: number;
}

export async function getAuditFeed(params: AuditFeedParams, token: string): Promise<AuditEntry[]> {
  const { getAuthedJson } = await import("@/lib/api/client");
  const qs = new URLSearchParams(
    Object.entries(params)
      .filter(([, v]) => v != null && v !== "")
      .map(([k, v]) => [k, String(v)])
  ).toString();
  // Backend returns a paginated envelope {items, total, limit, offset}; unwrap items.
  const res = await getAuthedJson<{ items: AuditEntry[] } | AuditEntry[]>(
    "audit",
    `/audit/feed${qs ? `?${qs}` : ""}`,
    token
  );
  return Array.isArray(res) ? res : (res.items ?? []);
}
