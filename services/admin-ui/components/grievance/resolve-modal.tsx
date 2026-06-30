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
  resolution_notes: z
    .string()
    .min(10, "Resolution notes must be at least 10 characters")
    .max(2000, "Resolution notes must be at most 2000 characters"),
});

type FormValues = z.infer<typeof schema>;

interface Props {
  grievanceId: string;
  officerToken?: string;
  onClose: () => void;
  onSuccess: (updated: GrievanceDetail) => void;
}

export function ResolveModal({ grievanceId, officerToken, onClose, onSuccess }: Props) {
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
    reset,
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { resolution_notes: "" },
  });

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        const form = document.getElementById("resolve-form") as HTMLFormElement | null;
        form?.requestSubmit();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  async function onSubmit(values: FormValues) {
    try {
      const res = await fetch(`/api/proxy/grievance/grievances/${grievanceId}/resolve`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(officerToken ? { Authorization: `Bearer ${officerToken}` } : {}),
        },
        body: JSON.stringify({
          resolution_notes: values.resolution_notes,
        }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => ({}))) as { detail?: string };
        toast.error(errBody.detail ?? `Error ${res.status}`);
        return;
      }
      const updated = (await res.json()) as GrievanceDetail;
      toast.success("Grievance marked as resolved. The citizen will be notified.");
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
          <DialogTitle>Mark as resolved</DialogTitle>
          <DialogDescription>
            Mark as resolved? The citizen will be notified via their preferred channel.
          </DialogDescription>
        </DialogHeader>

        <form id="resolve-form" onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="resolve-notes">Resolution notes</Label>
            <textarea
              id="resolve-notes"
              {...register("resolution_notes")}
              rows={5}
              placeholder="Describe the resolution — what was done and what the outcome was…"
              className={cn(
                "w-full rounded-md border bg-bg-base px-3 py-2",
                "text-small text-text-primary placeholder:text-text-muted",
                "resize-none transition-colors duration-[80ms]",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)] focus-visible:border-accent",
                errors.resolution_notes ? "border-status-error" : "border-border"
              )}
            />
            {errors.resolution_notes && (
              <p className="text-nano text-status-error">{errors.resolution_notes.message}</p>
            )}
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={isSubmitting}>
              {isSubmitting ? "Resolving…" : "Mark resolved"}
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
