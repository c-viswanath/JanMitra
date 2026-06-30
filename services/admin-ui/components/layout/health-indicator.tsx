"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type ServiceStatus = "ok" | "degraded" | "down" | "unknown";

interface AggregateHealth {
  orchestrator: ServiceStatus;
  social_registry: ServiceStatus;
  scheme: ServiceStatus;
  grievance: ServiceStatus;
  spar: ServiceStatus;
  asr_tts: ServiceStatus;
  voice_gateway: ServiceStatus;
  auth: ServiceStatus;
  redis: ServiceStatus;
  postgres: ServiceStatus;
  [key: string]: ServiceStatus;
}

const POLL_INTERVAL_MS = 30_000;

function overallStatus(health: AggregateHealth | null): ServiceStatus {
  if (!health) return "unknown";
  const values = Object.values(health) as ServiceStatus[];
  if (values.includes("down")) return "down";
  if (values.includes("degraded")) return "degraded";
  return "ok";
}

const DOT_CLASSES: Record<ServiceStatus, string> = {
  ok: "bg-status-success",
  degraded: "bg-status-warning",
  down: "bg-status-error",
  unknown: "bg-text-muted",
};

const LABEL: Record<ServiceStatus, string> = {
  ok: "All systems operational",
  degraded: "Some services degraded",
  down: "One or more services down",
  unknown: "Health status unknown",
};

const SERVICE_LABELS: Record<string, string> = {
  orchestrator: "Orchestrator",
  social_registry: "Social Registry",
  scheme: "Scheme Service",
  grievance: "Grievance Service",
  spar: "SPAR Service",
  asr_tts: "ASR/TTS Service",
  voice_gateway: "Voice Gateway",
  auth: "Auth Service",
  redis: "Redis",
  postgres: "Postgres",
};

export function HealthIndicator() {
  const [health, setHealth] = useState<AggregateHealth | null>(null);
  const [showTooltip, setShowTooltip] = useState(false);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  const fetchHealth = useCallback(async () => {
    try {
      const res = await fetch("/api/proxy/orchestrator/healthz/aggregate", {
        cache: "no-store",
      });
      // Accept 200 (all ok), 207 (degraded), 503 (down) — all return JSON
      if (res.ok || res.status === 207 || res.status === 503) {
        const data = (await res.json()) as AggregateHealth;
        setHealth(data);
      }
    } catch {
      // Network failure — leave previous state; unknown on first load
    }
  }, []);

  useEffect(() => {
    fetchHealth();
    const id = setInterval(fetchHealth, POLL_INTERVAL_MS);
    return () => clearInterval(id);
  }, [fetchHealth]);

  // Close tooltip on outside click
  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (
        tooltipRef.current &&
        buttonRef.current &&
        !tooltipRef.current.contains(e.target as Node) &&
        !buttonRef.current.contains(e.target as Node)
      ) {
        setShowTooltip(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const status = overallStatus(health);

  return (
    <div className="relative flex items-center">
      <button
        ref={buttonRef}
        type="button"
        aria-label={LABEL[status]}
        aria-expanded={showTooltip}
        onClick={() => setShowTooltip((v) => !v)}
        className="flex h-6 w-6 items-center justify-center rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        <span className={`h-2 w-2 rounded-full ${DOT_CLASSES[status]}`} aria-hidden />
      </button>

      {showTooltip && (
        <div
          ref={tooltipRef}
          role="tooltip"
          className="absolute right-0 top-8 z-50 w-56 rounded-lg border border-border bg-bg-surface p-3 shadow-lg"
        >
          <p className="mb-2 text-nano font-semibold uppercase tracking-wide text-text-muted">
            Service health
          </p>
          <ul className="space-y-1">
            {health ? (
              Object.entries(health).map(([key, val]) => (
                <li key={key} className="flex items-center justify-between gap-2">
                  <span className="text-small text-text-secondary">
                    {SERVICE_LABELS[key] ?? key}
                  </span>
                  <span
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_CLASSES[val as ServiceStatus] ?? DOT_CLASSES.unknown}`}
                    aria-label={val}
                  />
                </li>
              ))
            ) : (
              <li className="text-small text-text-muted">Loading...</li>
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
