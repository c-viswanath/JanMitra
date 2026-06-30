/**
 * Client-side PII redaction utilities for the admin UI.
 * These are display-layer transforms only — the canonical redaction
 * lives in shared/observability/redaction.py on the backend.
 */

/**
 * Redact an IP address for display.
 *
 * IPv4: keep first two octets, mask the rest → "192.168.x.x"
 * IPv6: keep first 64-bit group (4 hextets), mask the rest → "2001:db8:85a3:0:x:x:x:x"
 * Non-IP strings (null / undefined / empty) pass through unchanged.
 */
export function redactIp(ip: string | null | undefined): string {
  if (!ip) return ip ?? "";

  // IPv4: four decimal octets
  const v4 = /^(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}$/.exec(ip);
  if (v4) {
    return `${v4[1]}.${v4[2]}.x.x`;
  }

  // IPv6: colon-separated hextets (simplified — covers normal + mapped forms)
  if (ip.includes(":")) {
    const parts = ip.split(":");
    // Keep first 4 hextets (= 64 bits), replace the rest
    const kept = parts.slice(0, 4);
    const masked = parts.slice(4).map(() => "x");
    return [...kept, ...masked].join(":");
  }

  // Unrecognised format — return as-is (not an IP)
  return ip;
}
