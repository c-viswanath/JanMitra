import { cn } from "@/lib/utils/cn";
import { type VariantProps, cva } from "class-variance-authority";

const badgeVariants = cva(
  [
    "inline-flex items-center rounded-sm border px-1.5 py-0.5",
    "font-mono text-nano uppercase tracking-wider font-medium",
    "transition-colors duration-[80ms]",
  ],
  {
    variants: {
      tone: {
        default: "border-border bg-bg-elevated text-text-secondary",
        ok: "border-status-ok/30 bg-status-ok/10 text-status-ok",
        warn: "border-status-warn/30 bg-status-warn/10 text-status-warn",
        error: "border-status-error/30 bg-status-error/10 text-status-error",
        info: "border-status-info/30 bg-status-info/10 text-status-info",
        accent: "border-accent/30 bg-accent/10 text-accent",
      },
    },
    defaultVariants: {
      tone: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export { badgeVariants };
