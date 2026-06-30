"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { zodResolver } from "@hookform/resolvers/zod";
import { AlertTriangle, Info } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

// ---------------------------------------------------------------------------
// Schema
// ---------------------------------------------------------------------------

const guardrailsSchema = z.object({
  max_turns: z
    .number({ invalid_type_error: "Must be a number" })
    .int("Must be a whole number")
    .min(1, "Minimum 1")
    .max(50, "Maximum 50"),
  max_cost_inr: z
    .number({ invalid_type_error: "Must be a number" })
    .positive("Must be positive")
    .max(100, "Maximum ₹100"),
  max_tokens: z
    .number({ invalid_type_error: "Must be a number" })
    .int("Must be a whole number")
    .min(100, "Minimum 100")
    .max(200_000, "Maximum 200,000"),
  max_same_tool: z
    .number({ invalid_type_error: "Must be a number" })
    .int("Must be a whole number")
    .min(1, "Minimum 1")
    .max(20, "Maximum 20"),
  injection_guard_sensitivity: z.enum(["medium", "high"]),
});

type GuardrailsForm = z.infer<typeof guardrailsSchema>;

const DEFAULTS: GuardrailsForm = {
  max_turns: 8,
  max_cost_inr: 2.0,
  max_tokens: 4000,
  max_same_tool: 3,
  injection_guard_sensitivity: "medium",
};

// ---------------------------------------------------------------------------
// NumericField helper
// ---------------------------------------------------------------------------

function NumericField({
  id,
  label,
  hint,
  defaultValue,
  error,
  registration,
}: {
  id: string;
  label: string;
  hint: string;
  defaultValue: number;
  error?: string;
  registration: object;
}) {
  return (
    <div className="border-b border-border-soft py-5 last:border-0">
      <label htmlFor={id} className="mb-1.5 block text-small text-text-primary font-medium">
        {label}
      </label>
      <div className="flex items-start gap-4">
        <div className="flex flex-col gap-1">
          <Input
            id={id}
            type="number"
            step="any"
            placeholder={String(defaultValue)}
            className="w-28"
            {...registration}
          />
          {error && <p className="text-nano text-status-error">{error}</p>}
        </div>
        <p className="mt-1.5 text-small text-text-muted leading-snug max-w-sm">{hint}</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export default function GuardrailsPage() {
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");
  // Stub notice — backend PUT is not yet wired
  const [backendPending] = useState(true);

  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors, isDirty },
  } = useForm<GuardrailsForm>({
    resolver: zodResolver(guardrailsSchema),
    defaultValues: DEFAULTS,
  });

  const sensitivity = watch("injection_guard_sensitivity");

  // Fetch current guardrail values
  const fetchGuardrails = useCallback(async () => {
    setFetchError(null);
    try {
      const res = await fetch("/api/proxy/orchestrator/settings/guardrails");
      if (!res.ok) {
        if (res.status === 404 || res.status === 501) {
          // Backend not yet wired — silently use defaults
          reset(DEFAULTS);
          return;
        }
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as Partial<GuardrailsForm>;
      reset({ ...DEFAULTS, ...data });
    } catch (e) {
      // Non-fatal: show defaults, note error
      setFetchError(
        e instanceof Error ? e.message : "Could not load current values; showing defaults."
      );
      reset(DEFAULTS);
    }
  }, [reset]);

  useEffect(() => {
    fetchGuardrails();
  }, [fetchGuardrails]);

  async function onSubmit(data: GuardrailsForm) {
    setSaveStatus("saving");
    try {
      const res = await fetch("/api/proxy/orchestrator/settings/guardrails", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        setSaveStatus("error");
        return;
      }
      setSaveStatus("saved");
      setTimeout(() => setSaveStatus("idle"), 2500);
    } catch {
      setSaveStatus("error");
    }
  }

  function handleReset() {
    reset(DEFAULTS);
    setSaveStatus("idle");
  }

  return (
    <div>
      <div className="mb-6 flex items-center gap-2">
        <h2 className="text-h2 text-text-primary">Conversation Guardrails</h2>
        <span className="inline-flex items-center gap-1 rounded-sm border border-border bg-bg-elevated px-2 py-0.5 text-nano text-text-muted">
          <Info size={11} />
          Admins only
        </span>
      </div>

      {/* Backend pending notice */}
      {backendPending && (
        <div className="mb-5 flex items-start gap-2 rounded-md border border-status-info/30 bg-status-info/10 px-4 py-3">
          <Info size={14} className="mt-0.5 shrink-0 text-status-info" />
          <div>
            <p className="text-small text-status-info font-medium">Backend wiring pending</p>
            <p className="text-[12px] text-text-secondary mt-0.5">
              GET/PUT /settings/guardrails is not yet implemented on the orchestrator. The form
              shows defaults and Save will return a 501 until that endpoint is shipped.
            </p>
          </div>
        </div>
      )}

      {/* Fetch error (non-fatal) */}
      {fetchError && (
        <div className="mb-4 rounded-md border border-status-warn/30 bg-status-warn/10 px-4 py-2 text-[12px] text-status-warn">
          {fetchError}
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} noValidate>
        <div className="rounded-md border border-border bg-bg-surface px-4">
          <NumericField
            id="max_turns"
            label="Max turns per conversation"
            hint="Was 8. Recommended 6–10. Each turn is one user message + one agent response."
            defaultValue={DEFAULTS.max_turns}
            error={errors.max_turns?.message}
            registration={register("max_turns", { valueAsNumber: true })}
          />

          <NumericField
            id="max_cost_inr"
            label="Max cost per conversation (₹)"
            hint="Was ₹2.00. Cost averages ₹0.12/turn at Sonnet-4.6. Raises a handoff when exceeded."
            defaultValue={DEFAULTS.max_cost_inr}
            error={errors.max_cost_inr?.message}
            registration={register("max_cost_inr", { valueAsNumber: true })}
          />

          <NumericField
            id="max_tokens"
            label="Max total tokens"
            hint="Was 4,000. Hard cap to bound runaway loops. Includes prompt + completion tokens across all turns."
            defaultValue={DEFAULTS.max_tokens}
            error={errors.max_tokens?.message}
            registration={register("max_tokens", { valueAsNumber: true })}
          />

          <NumericField
            id="max_same_tool"
            label="Max same tool in a row"
            hint="Was 3. Bump if multi-scheme eligibility chains are being cut short."
            defaultValue={DEFAULTS.max_same_tool}
            error={errors.max_same_tool?.message}
            registration={register("max_same_tool", { valueAsNumber: true })}
          />

          {/* Injection guard sensitivity */}
          <div className="py-5">
            <p className="mb-2 text-small text-text-primary font-medium">
              Injection guard sensitivity
            </p>
            <div className="flex flex-col gap-2">
              <label className="flex items-center gap-3 cursor-pointer group">
                <input
                  type="radio"
                  value="medium"
                  {...register("injection_guard_sensitivity")}
                  className="sr-only"
                />
                <span
                  className={[
                    "inline-flex h-4 w-4 shrink-0 rounded-full border-2 transition-colors duration-[80ms]",
                    sensitivity === "medium"
                      ? "border-accent bg-accent"
                      : "border-border bg-bg-base",
                  ].join(" ")}
                  aria-hidden
                />
                <span className="text-small text-text-primary">
                  Block at medium+ confidence
                  <span className="ml-1.5 text-text-muted">
                    (default — catches most adversarial patterns)
                  </span>
                </span>
              </label>

              <label className="flex items-center gap-3 cursor-pointer group">
                <input
                  type="radio"
                  value="high"
                  {...register("injection_guard_sensitivity")}
                  className="sr-only"
                />
                <span
                  className={[
                    "inline-flex h-4 w-4 shrink-0 rounded-full border-2 transition-colors duration-[80ms]",
                    sensitivity === "high" ? "border-accent bg-accent" : "border-border bg-bg-base",
                  ].join(" ")}
                  aria-hidden
                />
                <span className="text-small text-text-primary">
                  Block at high confidence only
                  <span className="ml-1.5 text-text-muted">
                    (fewer false-positives, may miss subtle injections)
                  </span>
                </span>
              </label>
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="mt-5 flex items-center gap-3">
          <Button
            type="submit"
            variant="primary"
            size="sm"
            disabled={saveStatus === "saving" || !isDirty}
          >
            {saveStatus === "saving" ? "Saving…" : "Save changes"}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={handleReset}
            disabled={saveStatus === "saving"}
          >
            Reset to defaults
          </Button>

          {saveStatus === "saved" && <span className="text-small text-status-ok">Saved.</span>}
          {saveStatus === "error" && (
            <span className="text-small text-status-error">Save failed — check server logs.</span>
          )}
        </div>

        {/* Warning banner */}
        <div className="mt-5 flex items-start gap-2 rounded-md border border-status-warn/30 bg-status-warn/10 px-4 py-3">
          <AlertTriangle size={14} className="mt-0.5 shrink-0 text-status-warn" />
          <p className="text-[12px] text-status-warn">
            Changes apply immediately to all in-flight conversations. There is no rollback — set
            conservative values first.
          </p>
        </div>
      </form>
    </div>
  );
}
