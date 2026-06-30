import { cn } from "@/lib/utils/cn";
import { formatDuration } from "@/lib/utils/format";

interface SLABarProps {
  /** When the SLA deadline expires */
  deadline: Date;
  /** When the grievance was filed (start of SLA clock) */
  fromTime: Date;
  className?: string;
}

type SLATone = "ok" | "warn" | "error";

function getSLATone(remaining: number, total: number): SLATone {
  if (remaining < 0) return "error";
  const pct = remaining / total;
  if (pct < 0.25) return "error";
  if (pct < 0.5) return "warn";
  return "ok";
}

const barColors: Record<SLATone, string> = {
  ok: "bg-status-ok",
  warn: "bg-status-warn",
  error: "bg-status-error",
};

const textColors: Record<SLATone, string> = {
  ok: "text-status-ok",
  warn: "text-status-warn",
  error: "text-status-error",
};

export function SLABar({ deadline, fromTime, className }: SLABarProps) {
  const now = new Date();
  const totalMs = deadline.getTime() - fromTime.getTime();
  const remainingMs = deadline.getTime() - now.getTime();
  const tone = getSLATone(remainingMs, totalMs);

  // Clamp pct: 0 = fully elapsed/breached, 1 = just started
  const pct = Math.max(0, Math.min(1, remainingMs / totalMs));

  const label =
    remainingMs < 0
      ? `Breached ${formatDuration(Math.abs(remainingMs))} ago`
      : `${formatDuration(remainingMs)} until breach`;

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      {/* Note: progressbar role without tabIndex is intentional — this is a visual indicator, not interactive */}
      {/* biome-ignore lint/a11y/useFocusableInteractive: progress bar is display-only */}
      <div
        className="h-1.5 w-full rounded-full bg-bg-elevated overflow-hidden"
        role="progressbar"
        aria-valuenow={Math.round(pct * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
      >
        <div
          className={cn("h-full rounded-full transition-all", barColors[tone])}
          style={{ width: `${pct * 100}%` }}
        />
      </div>
      <span className={cn("text-nano font-mono", textColors[tone])}>{label}</span>
    </div>
  );
}
