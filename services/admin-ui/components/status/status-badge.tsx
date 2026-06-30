import { cn } from "@/lib/utils/cn";

type Tone = "ok" | "warn" | "error" | "info" | "neutral";

const toneStyles: Record<Tone, string> = {
  ok: "border-status-ok/30 bg-status-ok/10 text-status-ok",
  warn: "border-status-warn/30 bg-status-warn/10 text-status-warn",
  error: "border-status-error/30 bg-status-error/10 text-status-error",
  info: "border-status-info/30 bg-status-info/10 text-status-info",
  neutral: "border-border bg-bg-elevated text-text-secondary",
};

interface StatusBadgeProps {
  tone: Tone;
  children: React.ReactNode;
  className?: string;
}

export function StatusBadge({ tone, children, className }: StatusBadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm border px-1.5 py-0.5",
        "font-mono text-nano uppercase tracking-wider font-medium",
        toneStyles[tone],
        className
      )}
    >
      {children}
    </span>
  );
}
