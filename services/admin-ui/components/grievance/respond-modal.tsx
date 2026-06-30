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
  notes: z
    .string()
    .min(10, "Response must be at least 10 characters")
    .max(2000, "Response must be at most 2000 characters"),
  notify_citizen: z.boolean().optional(),
});

type FormValues = z.infer<typeof schema>;

interface Props {
  grievanceId: string;
  officerToken?: string;
  onClose: () => void;
  onSuccess: (updated: GrievanceDetail) => void;
}

export function RespondModal({ grievanceId, officerToken, onClose, onSuccess }: Props) {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    reset,
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { notes: "", notify_citizen: false },
  });

  // ESC and outside-click are handled by Radix Dialog
  // CMD+Enter submit is handled by the keydown listener below
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        // Trigger form submit
        const form = document.getElementById("respond-form") as HTMLFormElement | null;
        form?.requestSubmit();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function onSubmit(values: FormValues) {
    try {
      const res = await fetch(`/api/proxy/grievance/grievances/${grievanceId}/respond`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(officerToken ? { Authorization: `Bearer ${officerToken}` } : {}),
        },
        body: JSON.stringify({
          notes: values.notes,
          notify_citizen: values.notify_citizen ?? false,
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        toast.error(errBody.detail ?? `Error ${res.status}`);
        return;
      }
      const updated = (await res.json()) as GrievanceDetail;
      toast.success("Response submitted");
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
          <DialogTitle>Reply to citizen</DialogTitle>
          <DialogDescription>
            Your response will be logged as an event. Optionally notify the citizen via SMS.
          </DialogDescription>
        </DialogHeader>

        <form id="respond-form" onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="respond-notes">Response</Label>
            <textarea
              id="respond-notes"
              {...register("notes")}
              rows={5}
              placeholder="Describe the action taken or information provided to the citizen…"
              className={cn(
                "w-full rounded-md border bg-bg-base px-3 py-2",
                "text-small text-text-primary placeholder:text-text-muted",
                "resize-none transition-colors duration-[80ms]",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)] focus-visible:border-accent",
                errors.notes ? "border-status-error" : "border-border"
              )}
            />
            {errors.notes && <p className="text-nano text-status-error">{errors.notes.message}</p>}
          </div>

          <div className="flex items-center gap-2">
            <input
              id="respond-notify"
              type="checkbox"
              {...register("notify_citizen")}
              className="h-3.5 w-3.5 rounded-sm border border-border bg-bg-base accent-accent"
            />
            <Label
              htmlFor="respond-notify"
              className="text-small text-text-secondary font-normal cursor-pointer"
            >
              Send SMS to citizen
            </Label>
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={isSubmitting}>
              {isSubmitting ? "Submitting…" : "Submit response"}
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
