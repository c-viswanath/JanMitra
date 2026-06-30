import { format, formatDistanceToNow, intervalToDuration } from "date-fns";

/**
 * "3 minutes ago", "2 days ago", etc.
 */
export function formatRelativeTime(date: Date | string | number | null | undefined): string {
  if (date === null || date === undefined || date === "") return "—";
  const d = new Date(date);
  if (Number.isNaN(d.getTime())) return "—";
  return formatDistanceToNow(d, { addSuffix: true });
}

/**
 * "12 Mar 2026 10:42" in a compact locale-aware format.
 */
export function formatDate(date: Date | string | number | null | undefined): string {
  if (date === null || date === undefined || date === "") return "—";
  const d = new Date(date);
  if (Number.isNaN(d.getTime())) return "—";
  return format(d, "dd MMM yyyy HH:mm");
}

/**
 * "₹1,234.56" — Indian rupee formatting.
 */
export function formatINR(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amount);
}

/**
 * Given a duration in milliseconds, returns a human label like "8h", "3m 20s", "45s".
 */
export function formatDuration(ms: number): string {
  const totalSeconds = Math.floor(Math.abs(ms) / 1000);
  if (totalSeconds < 60) return `${totalSeconds}s`;
  const duration = intervalToDuration({ start: 0, end: Math.abs(ms) });
  const parts: string[] = [];
  if (duration.days && duration.days > 0) parts.push(`${duration.days}d`);
  if (duration.hours && duration.hours > 0) parts.push(`${duration.hours}h`);
  if (duration.minutes && duration.minutes > 0) parts.push(`${duration.minutes}m`);
  if (parts.length === 0 && duration.seconds && duration.seconds > 0)
    parts.push(`${duration.seconds}s`);
  return parts.slice(0, 2).join(" ") || "0s";
}

/**
 * Client-side phone redaction: shows first 3 + last 2 digits, masks the rest.
 * +91 98765 43210 → +91 98●●● ●●210
 * Only for UI preview; server-side redaction is authoritative.
 */
export function redactPhone(phone: string): string {
  // Normalize: strip spaces/dashes
  const digits = phone.replace(/\D/g, "");
  if (digits.length < 6) return "●".repeat(phone.length);
  const prefix = digits.slice(0, 3);
  const suffix = digits.slice(-3);
  const masked = "●".repeat(Math.max(0, digits.length - 6));
  return `+${prefix} ${masked} ${suffix}`;
}
