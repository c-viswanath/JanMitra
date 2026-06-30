"use client";

import { cn } from "@/lib/utils/cn";
import { toast } from "sonner";

/**
 * Abbreviates a long ID string: shows first 5 + "…" + last 5.
 * For short IDs (<= 12 chars) shows them in full.
 */
function abbreviate(id: string): string {
  if (id.length <= 12) return id;
  return `${id.slice(0, 5)}…${id.slice(-5)}`;
}

interface IDPillProps {
  id: string;
  className?: string;
}

export function IDPill({ id, className }: IDPillProps) {
  function handleCopy() {
    navigator.clipboard.writeText(id).then(() => {
      toast("Copied", { duration: 1500 });
    });
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      title={`Copy: ${id}`}
      aria-label={`ID: ${id}. Click to copy.`}
      className={cn(
        "inline-flex items-center rounded-sm px-1.5 py-0.5",
        "bg-mono-bg text-mono-fg font-mono text-[12px]",
        "hover:bg-bg-elevated transition-colors duration-[80ms]",
        "cursor-pointer select-none",
        className
      )}
    >
      {abbreviate(id)}
    </button>
  );
}
