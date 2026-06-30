import { requireOfficer } from "@/lib/auth/middleware";
import { CheckCircle, Info, XCircle } from "lucide-react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface KeyStatus {
  name: string;
  envVar: string;
  description: string;
  // We never render values. Status only.
  set: boolean;
  // Last rotation date if we can surface it — placeholder for Phase 5.
  lastRotated: string | null;
}

// ---------------------------------------------------------------------------
// Static key manifest — actual "set" state derived from env var presence.
// The UI service cannot and must not transmit secret values to the browser.
// We surface only whether the env var is defined (truthy) on the server.
// ---------------------------------------------------------------------------

function buildKeyStatuses(): KeyStatus[] {
  return [
    {
      name: "PII Encryption Key",
      envVar: "JANMITRA_PII_KEY",
      description:
        "Symmetric key used by pgp_sym_encrypt/decrypt for all PII fields. " +
        "Rotation requires a full re-encryption migration (deferred to Phase 6).",
      set: !!(process.env.JANMITRA_PII_KEY ?? ""),
      lastRotated: null,
    },
    {
      name: "Bhashini API Key",
      envVar: "BHASHINI_API_KEY",
      description:
        "Used by the asr-tts-service for speech-to-text and text-to-speech " +
        "in Odia, Hindi, Santali, Kui, and Ho. Currently backed by FakeBhashiniClient.",
      set: !!(process.env.BHASHINI_API_KEY ?? ""),
      lastRotated: null,
    },
    {
      name: "Exotel API Key",
      envVar: "EXOTEL_API_KEY",
      description:
        "Telephony credentials for the voice-gateway Exotel webhook. " +
        "Currently backed by FakeExotelClient — real key needed for live calls.",
      set: !!(process.env.EXOTEL_API_KEY ?? ""),
      lastRotated: null,
    },
    {
      name: "Anthropic API Key",
      envVar: "ANTHROPIC_API_KEY",
      description:
        "Used by shared/clients/llm.py for all Claude model calls. " +
        "Required for production; Ollama local fallback used in development.",
      set: !!(process.env.ANTHROPIC_API_KEY ?? ""),
      lastRotated: null,
    },
  ];
}

// ---------------------------------------------------------------------------
// KeyRow
// ---------------------------------------------------------------------------

function KeyRow({ ks }: { ks: KeyStatus }) {
  return (
    <div className="flex items-start gap-4 border-b border-border-soft py-4 last:border-0">
      {/* Status icon */}
      <div className="mt-0.5 shrink-0">
        {ks.set ? (
          <CheckCircle size={16} className="text-status-ok" aria-label="Set" />
        ) : (
          <XCircle size={16} className="text-status-error" aria-label="Not set" />
        )}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-0.5">
          <span className="text-small text-text-primary font-medium">{ks.name}</span>
          <span className="font-mono text-nano text-text-muted bg-mono-bg rounded-sm px-1.5 py-0.5">
            {ks.envVar}
          </span>
          <span
            className={[
              "inline-flex items-center rounded-sm border px-1.5 py-0.5 font-mono text-nano uppercase",
              ks.set
                ? "border-status-ok/30 bg-status-ok/10 text-status-ok"
                : "border-status-error/30 bg-status-error/10 text-status-error",
            ].join(" ")}
          >
            {ks.set ? "Set" : "Missing"}
          </span>
        </div>
        <p className="text-[12px] text-text-muted leading-relaxed max-w-lg">{ks.description}</p>
        {ks.set && (
          <p className="mt-1 text-nano text-text-muted">
            Last rotated:{" "}
            {ks.lastRotated ?? (
              <span className="italic">Not tracked in Phase 5 — check Secret Manager.</span>
            )}
          </p>
        )}
      </div>

      {/* Value — never shown */}
      <div className="shrink-0 font-mono text-[12px] text-text-muted bg-mono-bg rounded-sm px-2 py-1 select-none">
        {"●".repeat(24)}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default async function KeysPage() {
  await requireOfficer("admin");
  const keys = buildKeyStatuses();

  const missingCount = keys.filter((k) => !k.set).length;

  return (
    <div>
      <div className="mb-6 flex items-center gap-2">
        <h2 className="text-h2 text-text-primary">API Keys &amp; Secrets</h2>
        <span className="inline-flex items-center gap-1 rounded-sm border border-border bg-bg-elevated px-2 py-0.5 text-nano text-text-muted">
          <Info size={11} />
          Admins only
        </span>
      </div>

      {/* Advisory banner */}
      <div className="mb-5 flex items-start gap-2 rounded-md border border-border bg-bg-surface px-4 py-3">
        <Info size={14} className="mt-0.5 shrink-0 text-text-secondary" />
        <p className="text-[12px] text-text-secondary leading-relaxed">
          Secret values are never displayed. This page shows only whether each key is configured. To
          rotate a key, update the Secret Manager entry and restart the affected service pod. Never
          commit secrets to version control.
        </p>
      </div>

      {/* Missing keys warning */}
      {missingCount > 0 && (
        <div className="mb-5 flex items-start gap-2 rounded-md border border-status-error/30 bg-status-error/10 px-4 py-3">
          <XCircle size={14} className="mt-0.5 shrink-0 text-status-error" />
          <p className="text-[12px] text-status-error">
            {missingCount} key{missingCount > 1 ? "s are" : " is"} not configured. The services
            depending on {missingCount > 1 ? "them" : "it"} will use stub fallbacks or fail at
            runtime.
          </p>
        </div>
      )}

      {/* Key list */}
      <div className="rounded-md border border-border bg-bg-surface px-4">
        {keys.map((ks) => (
          <KeyRow key={ks.envVar} ks={ks} />
        ))}
      </div>

      <p className="mt-4 text-nano text-text-muted">
        In production, secrets are managed via GCP Secret Manager and pulled by the External Secrets
        Operator into Kubernetes secrets. See{" "}
        <span className="font-mono">helm/janmitra/templates/secrets-external.yaml</span>.
      </p>
    </div>
  );
}
