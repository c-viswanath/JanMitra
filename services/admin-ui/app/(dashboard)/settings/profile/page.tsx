import { StatusBadge } from "@/components/status/status-badge";
import { Button } from "@/components/ui/button";
import { requireOfficer } from "@/lib/auth/middleware";
import { Lock } from "lucide-react";

// ---------------------------------------------------------------------------
// Field row — read-only profile field
// ---------------------------------------------------------------------------

function ProfileField({
  label,
  value,
  mono = false,
}: {
  label: string;
  value: React.ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="flex items-start gap-0 border-b border-border-soft py-3 last:border-0">
      <span className="w-40 shrink-0 text-small text-text-secondary">{label}</span>
      <span
        className={[
          "flex-1 text-small text-text-primary",
          mono ? "font-mono text-[12px] text-mono-fg" : "",
        ].join(" ")}
      >
        {value}
      </span>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default async function ProfilePage() {
  const officer = await requireOfficer();

  const roleTone: "ok" | "warn" | "info" | "neutral" =
    officer.role === "admin" ? "warn" : officer.role === "supervisor" ? "ok" : "info";

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h2 className="text-h2 text-text-primary">Profile</h2>

        {/* Disabled edit button with tooltip explaining why */}
        <div className="group relative">
          <Button variant="secondary" size="sm" disabled aria-disabled="true">
            <Lock size={13} />
            Edit profile
          </Button>
          <div
            className={[
              /* off-scale justified: top-9 (36px) clears h-8 (32px) button + 1px border */
              "pointer-events-none absolute right-0 top-9 z-50 w-64 rounded-md",
              "border border-border bg-bg-elevated px-3 py-2",
              "text-nano text-text-secondary opacity-0 group-hover:opacity-100",
              "transition-opacity duration-[80ms]",
            ].join(" ")}
            role="tooltip"
          >
            Contact your district admin to update profile information.
          </div>
        </div>
      </div>

      <div className="rounded-md border border-border bg-bg-surface px-4">
        <ProfileField label="Name" value={officer.name ?? "—"} />
        <ProfileField label="Email" value={officer.email ?? "—"} />

        {/* Phone is the officer's own — still shown redacted; a ConsentGate
            is not needed for self-access in Phase 5 pilot, but we apply
            client-side masking for screen-share safety. */}
        <ProfileField
          label="Phone"
          value={
            <span className="font-mono text-[12px] text-text-secondary">
              {/* Officer phone is not in the JWT claims — show placeholder */}
              +91 ●●●●● ●●●●●
            </span>
          }
        />

        <ProfileField
          label="Role"
          value={<StatusBadge tone={roleTone}>{officer.role}</StatusBadge>}
        />

        <ProfileField
          label="District"
          value={officer.district ?? <span className="text-text-muted">—</span>}
        />

        <ProfileField
          label="Block"
          value={officer.block ?? <span className="text-text-muted">—</span>}
        />

        <ProfileField label="Officer ID" value={officer.id} mono />

        {/* last_login_at is not in the JWT; would require a GET /auth/me call.
            Shown as static hint for Phase 5. */}
        <ProfileField
          label="Last login"
          value={
            <span className="text-text-muted text-small">
              Not available — shown after auth service GET /auth/me is wired.
            </span>
          }
        />
      </div>

      <p className="mt-4 text-nano text-text-muted">
        Profile changes require a district admin. Raise a request via your chain of command.
      </p>
    </div>
  );
}
