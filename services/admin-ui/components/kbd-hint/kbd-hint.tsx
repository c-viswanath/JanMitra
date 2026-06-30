import { cn } from "@/lib/utils/cn";

interface KbdHintProps {
  children: React.ReactNode;
  className?: string;
}

export function KbdHint({ children, className }: KbdHintProps) {
  return (
    <kbd
      className={cn(
        "inline-flex items-center justify-center rounded border border-border",
        "bg-bg-elevated px-1 py-0.5",
        "font-mono text-nano text-text-muted leading-none",
        "select-none",
        className
      )}
    >
      {children}
    </kbd>
  );
}
