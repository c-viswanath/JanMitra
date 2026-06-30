"use client";

import { StatusBadge } from "@/components/status/status-badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { formatDate } from "@/lib/utils/format";
import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface Officer {
  officer_id: string;
  name: string;
  email: string;
  role: "officer" | "admin" | "supervisor";
  block: string | null;
  active: boolean;
  last_login_at: string | null;
}

// ---------------------------------------------------------------------------
// Add officer form schema
// ---------------------------------------------------------------------------

const addOfficerSchema = z.object({
  name: z.string().min(2, "Name must be at least 2 characters"),
  email: z.string().email("Enter a valid email"),
  phone_e164: z
    .string()
    .regex(/^\+91[6-9]\d{9}$/, "Enter a valid Indian mobile number (+91XXXXXXXXXX)"),
  role: z.enum(["officer", "admin", "supervisor"]),
  block: z.string().optional(),
});

type AddOfficerForm = z.infer<typeof addOfficerSchema>;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function roleTone(role: string): "ok" | "warn" | "error" | "info" | "neutral" {
  if (role === "admin") return "warn";
  if (role === "supervisor") return "ok";
  return "info";
}

// ---------------------------------------------------------------------------
// Add officer modal
// ---------------------------------------------------------------------------

function AddOfficerModal({
  open,
  onClose,
  onAdded,
}: {
  open: boolean;
  onClose: () => void;
  onAdded: () => void;
}) {
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<AddOfficerForm>({
    resolver: zodResolver(addOfficerSchema),
    defaultValues: { role: "officer" },
  });

  const [serverError, setServerError] = useState<string | null>(null);

  async function onSubmit(data: AddOfficerForm) {
    setServerError(null);
    try {
      const res = await fetch("/api/proxy/auth/officers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { detail?: string };
        setServerError(body.detail ?? `Server error (${res.status})`);
        return;
      }
      reset();
      onAdded();
      onClose();
    } catch {
      setServerError("Network error — please try again.");
    }
  }

  function handleOpenChange(v: boolean) {
    if (!v) {
      reset();
      setServerError(null);
      onClose();
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Add officer</DialogTitle>
        </DialogHeader>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
          {/* Name */}
          <div className="space-y-1">
            <label htmlFor="name" className="text-small text-text-secondary">
              Full name
            </label>
            <Input
              id="name"
              placeholder="Ranjit Kumar Mohapatra"
              {...register("name")}
              aria-invalid={!!errors.name}
            />
            {errors.name && <p className="text-nano text-status-error">{errors.name.message}</p>}
          </div>

          {/* Email */}
          <div className="space-y-1">
            <label htmlFor="email" className="text-small text-text-secondary">
              Email
            </label>
            <Input
              id="email"
              type="email"
              placeholder="officer@odisha.gov.in"
              {...register("email")}
              aria-invalid={!!errors.email}
            />
            {errors.email && <p className="text-nano text-status-error">{errors.email.message}</p>}
          </div>

          {/* Phone */}
          <div className="space-y-1">
            <label htmlFor="phone" className="text-small text-text-secondary">
              Phone (E.164)
            </label>
            <Input
              id="phone"
              type="tel"
              placeholder="+919000000001"
              {...register("phone_e164")}
              aria-invalid={!!errors.phone_e164}
            />
            {errors.phone_e164 && (
              <p className="text-nano text-status-error">{errors.phone_e164.message}</p>
            )}
          </div>

          {/* Role */}
          <div className="space-y-1">
            <label htmlFor="role" className="text-small text-text-secondary">
              Role
            </label>
            <select
              id="role"
              {...register("role")}
              className={[
                "flex h-8 w-full rounded-md border border-border bg-bg-base px-3 py-1",
                "text-small text-text-primary",
                "transition-colors duration-[80ms]",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)] focus-visible:border-accent",
              ].join(" ")}
            >
              <option value="officer">Officer</option>
              <option value="admin">Admin</option>
              <option value="supervisor">Supervisor</option>
            </select>
          </div>

          {/* Block */}
          <div className="space-y-1">
            <label htmlFor="block" className="text-small text-text-secondary">
              Block <span className="text-text-muted">(optional)</span>
            </label>
            <Input id="block" placeholder="Baripada" {...register("block")} />
          </div>

          {/* Server error */}
          {serverError && (
            <p className="rounded-sm border border-status-error/30 bg-status-error/10 px-3 py-2 text-[12px] text-status-error">
              {serverError}
            </p>
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => handleOpenChange(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" disabled={isSubmitting}>
              {isSubmitting ? "Adding…" : "Add officer"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function OfficersPage() {
  const [officers, setOfficers] = useState<Officer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);

  const fetchOfficers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/proxy/auth/officers");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = (await res.json()) as Officer[];
      setOfficers(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load officers");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchOfficers();
  }, [fetchOfficers]);

  async function toggleActive(officerId: string, current: boolean) {
    try {
      const res = await fetch(`/api/proxy/auth/officers/${officerId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: !current }),
      });
      if (res.ok) {
        setOfficers((prev) =>
          prev.map((o) => (o.officer_id === officerId ? { ...o, active: !current } : o))
        );
      }
    } catch {
      // Silently ignore — the toggle will snap back on next fetch
    }
  }

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h2 className="text-h2 text-text-primary">Officers</h2>
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="icon"
            onClick={fetchOfficers}
            aria-label="Refresh officers list"
          >
            <RefreshCw size={14} />
          </Button>
          <Button variant="primary" size="sm" onClick={() => setShowAdd(true)}>
            <Plus size={14} />
            Add officer
          </Button>
        </div>
      </div>

      <div className="rounded-md border border-border bg-bg-surface">
        {/* Header */}
        <div
          className="grid border-b border-border px-3 text-h3 text-text-muted"
          style={{
            gridTemplateColumns: "1fr 180px 80px 120px 100px 140px",
            height: 32,
            alignItems: "center",
          }}
        >
          <span>Name / Email</span>
          <span>Role</span>
          <span>Block</span>
          <span>Active</span>
          <span>Last login</span>
          <span />
        </div>

        {/* Loading */}
        {loading && (
          <div className="space-y-0">
            {Array.from({ length: 5 }).map((_, i) => (
              <div
                // biome-ignore lint/suspicious/noArrayIndexKey: anonymous skeleton rows have no stable id
                key={i}
                className="h-12 animate-pulse border-b border-border-soft last:border-0"
                style={{ animationDelay: `${i * 80}ms` }}
              />
            ))}
          </div>
        )}

        {/* Error */}
        {!loading && error && (
          <div className="flex items-center gap-2 px-4 py-6 text-status-error text-small">
            {error}
            <Button variant="ghost" size="sm" onClick={fetchOfficers}>
              Retry
            </Button>
          </div>
        )}

        {/* Empty state */}
        {!loading && !error && officers.length === 0 && (
          <div className="px-4 py-8 text-center text-text-muted text-small">
            No officers in this district yet. Add the first officer above.
          </div>
        )}

        {/* Rows */}
        {!loading && !error && officers.length > 0 && (
          <div>
            {officers.map((o) => (
              <div
                key={o.officer_id}
                className="grid items-center border-b border-border-soft px-3 last:border-0"
                style={{
                  gridTemplateColumns: "1fr 180px 80px 120px 100px 140px",
                  minHeight: 48,
                }}
              >
                {/* Name + email */}
                <div className="flex flex-col justify-center py-2 min-w-0">
                  <span className="text-small text-text-primary font-medium truncate">
                    {o.name}
                  </span>
                  <span className="text-nano text-text-muted truncate">{o.email}</span>
                </div>

                {/* Role */}
                <span>
                  <StatusBadge tone={roleTone(o.role)}>{o.role}</StatusBadge>
                </span>

                {/* Block */}
                <span className="text-small text-text-secondary truncate">{o.block ?? "—"}</span>

                {/* Active toggle */}
                <span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={o.active}
                    onClick={() => toggleActive(o.officer_id, o.active)}
                    className={[
                      "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent",
                      "transition-colors duration-[80ms] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring)]",
                      o.active ? "bg-status-ok" : "bg-border",
                    ].join(" ")}
                  >
                    <span
                      className={[
                        "pointer-events-none inline-block h-4 w-4 rounded-full bg-bg-base shadow-none",
                        "transition-transform duration-[80ms]",
                        o.active ? "translate-x-4" : "translate-x-0",
                      ].join(" ")}
                    />
                  </button>
                </span>

                {/* Last login */}
                <span className="font-mono text-nano text-text-muted">
                  {o.last_login_at ? formatDate(o.last_login_at) : "Never"}
                </span>

                {/* Spacer */}
                <span />
              </div>
            ))}
          </div>
        )}
      </div>

      <AddOfficerModal open={showAdd} onClose={() => setShowAdd(false)} onAdded={fetchOfficers} />
    </div>
  );
}
