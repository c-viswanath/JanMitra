"use client";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import type { GrievanceDetail } from "@/lib/api/grievances";
import { cn } from "@/lib/utils/cn";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

const schema = z.object({
  level: z.enum(["1", "2"]),
  reason: z
    .string()
    .min(10, "Reason must be at least 10 characters")
    .max(1000, "Reason must be at most 1000 characters"),
});

type FormValues = z.infer<typeof schema>;

interface Props {
  grievanceId: string;
  officerToken?: string;
  onClose: () => void;
  onSuccess: (updated: GrievanceDetail) => void;
}

export function EscalateModal({ grievanceId, officerToken, onClose, onSuccess }: Props) {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    reset,
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { level: "1", reason: "" },
  });

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        const form = document.getElementById("escalate-form") as HTMLFormElement | null;
        form?.requestSubmit();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function onSubmit(values: FormValues) {
    try {
      const res = await fetch(`/api/proxy/grievance/grievances/${grievanceId}/escalate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(officerToken ? { Authorization: `Bearer ${officerToken}` } : {}),
        },
        body: JSON.stringify({
          reason: values.reason,
          escalation_level: Number(values.level),
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        toast.error(errBody.detail ?? `Error ${res.status}`);
        return;
      }
      const updated = (await res.json()) as GrievanceDetail;
      toast.success("Grievance escalated");
      reset();
      onSuccess(updated);
    } catch {
      toast.error("Network error. Please try again.");
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Escalate grievance</DialogTitle>
          <DialogDescription>
            Escalating moves this grievance to the next review level and notifies the department
            supervisor.
          </DialogDescription>
        </DialogHeader>

        <form id="escalate-form" onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          {/* Escalation level */}
          <fieldset className="space-y-1.5">
            <legend className="text-small font-medium text-text-primary">Escalation level</legend>
            <div className="flex flex-col gap-2 mt-1">
              {[
                { value: "1", label: "Level 1 — District officer" },
                { value: "2", label: "Level 2 — State department head" },
              ].map(({ value, label }) => (
                <label
                  key={value}
                  className="flex items-center gap-2 text-small text-text-secondary cursor-pointer"
                >
                  <input
                    type="radio"
                    value={value}
                    {...register("level")}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>

          {/* Reason */}
          <div className="space-y-1.5">
            <Label htmlFor="escalate-reason">Reason</Label>
            <textarea
              id="escalate-reason"
              {...register("reason")}
              rows={4}
              placeholder="Explain why this grievance needs to be escalated…"
              className={cn(
                "w-full rounded-md border bg-bg-base px-3 py-2",
                "text-small text-text-primary placeholder:text-text-muted",
                "resize-none transition-colors duration-[80ms]",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)] focus-visible:border-accent",
                errors.reason ? "border-status-error" : "border-border"
              )}
            />
            {errors.reason && (
              <p className="text-nano text-status-error">{errors.reason.message}</p>
            )}
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={isSubmitting}>
              {isSubmitting ? "Escalating…" : "Escalate"}
            </Button>
          </DialogFooter>
        </form>

        <p className="text-nano text-text-muted mt-2">
          Press <kbd className="font-mono bg-mono-bg px-1 py-0.5 rounded-sm text-mono-fg">⌘↵</kbd>{" "}
          to submit
        </p>
      </DialogContent>
    </Dialog>
  );
}
