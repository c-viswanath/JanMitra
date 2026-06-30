"use client";

import { cn } from "@/lib/utils/cn";
import { Eye } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

interface ConsentGateProps {
  citizenId: string;
  field: "phone" | "aadhaar" | "address" | "dob" | "name";
  purpose: string;
  maskedValue: string;
  className?: string;
}

/**
 * Shows a masked PII value by default.
 * On "Reveal" click: POSTs to /api/proxy/consent/reveal, which calls auth-service
 * to gate the read, write audit_log, and return the plaintext.
 * Shows a brief audit notice after reveal.
 */
export function ConsentGate({
  citizenId,
  field,
  purpose,
  maskedValue,
  className,
}: ConsentGateProps) {
  const [revealed, setRevealed] = useState(false);
  const [plaintext, setPlaintext] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [revealedAt, setRevealedAt] = useState<Date | null>(null);

  async function handleReveal() {
    setLoading(true);
    try {
      const res = await fetch("/api/proxy/social-registry/pii/reveal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ citizen_id: citizenId, field, purpose }),
      });
      if (!res.ok) {
        toast.error("Cannot reveal — consent not granted or access denied.");
        return;
      }
      const data = await res.json();
      setPlaintext(data.value as string);
      setRevealedAt(new Date());
      setRevealed(true);
    } catch {
      toast.error("Failed to reveal. Check network.");
    } finally {
      setLoading(false);
    }
  }

  if (revealed && plaintext) {
    return (
      <span className={cn("inline-flex flex-col gap-0.5", className)}>
        <span className="text-text-primary">{plaintext}</span>
        <span className="text-nano text-text-muted font-mono">
          Logged at{" "}
          {revealedAt?.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}
        </span>
      </span>
    );
  }

  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <span className="font-mono text-[12px] text-text-muted tracking-widest">{maskedValue}</span>
      <button
        type="button"
        onClick={handleReveal}
        disabled={loading}
        aria-label={`Reveal ${field} (audited)`}
        className={cn(
          "inline-flex items-center gap-1 rounded-sm border border-border px-1.5 py-0.5",
          "text-nano text-text-muted",
          "hover:border-accent hover:text-accent transition-colors duration-[80ms]",
          "disabled:opacity-40 disabled:pointer-events-none"
        )}
      >
        <Eye size={11} aria-hidden />
        {loading ? "…" : "Reveal"}
      </button>
    </span>
  );
}
