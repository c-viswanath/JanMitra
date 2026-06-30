import { KbdHint } from "@/components/kbd-hint/kbd-hint";
import { Shell } from "@/components/layout/shell";
import { requireOfficer } from "@/lib/auth/middleware";

// ---------------------------------------------------------------------------
// Data
// ---------------------------------------------------------------------------

interface ShortcutGroup {
  title: string;
  shortcuts: { keys: string[]; label: string }[];
}

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: "Navigation",
    shortcuts: [
      { keys: ["⌘", "K"], label: "Open command palette" },
      { keys: ["G", "H"], label: "Go to Home" },
      { keys: ["G", "C"], label: "Go to Conversations" },
      { keys: ["G", "G"], label: "Go to Grievances" },
      { keys: ["G", "S"], label: "Go to SLA dashboard" },
      { keys: ["G", "E"], label: "Go to Evals" },
      { keys: ["G", "A"], label: "Go to Audit log" },
      { keys: ["G", "T"], label: "Go to Try JanMitra" },
    ],
  },
  {
    title: "Lists and tables",
    shortcuts: [
      { keys: ["J"], label: "Move selection down" },
      { keys: ["K"], label: "Move selection up" },
      { keys: ["Enter"], label: "Open selected row (drawer)" },
      { keys: ["Esc"], label: "Close drawer or modal" },
      { keys: ["/"], label: "Focus the search / filter input" },
      { keys: ["⌘", "Enter"], label: "Confirm / submit active modal" },
    ],
  },
  {
    title: "Grievances",
    shortcuts: [
      { keys: ["R"], label: "Reply to focused grievance" },
      { keys: ["E"], label: "Escalate focused grievance" },
      { keys: ["X"], label: "Resolve focused grievance" },
    ],
  },
  {
    title: "Global",
    shortcuts: [
      { keys: ["?"], label: "Open this help page" },
      { keys: ["⌘", "\\"], label: "Toggle sidebar expand / collapse" },
    ],
  },
];

interface LocationHint {
  page: string;
  href: string;
  description: string;
}

const LOCATION_HINTS: LocationHint[] = [
  {
    page: "/home",
    href: "/home",
    description:
      "Your daily summary: stat cards, recent conversations, grievances needing attention.",
  },
  {
    page: "/conversations",
    href: "/conversations",
    description:
      "All conversations across channels (voice, WhatsApp, SMS, web). Click a row to read the full transcript with tool-call timeline.",
  },
  {
    page: "/grievances",
    href: "/grievances",
    description:
      "Grievance queue with SLA bars. Table or kanban view. Respond, escalate, and resolve from the right drawer.",
  },
  {
    page: "/citizens/search",
    href: "/citizens/search",
    description:
      "Consent-gated citizen lookup. Searching reveals PII only after writing an audit_log row.",
  },
  {
    page: "/sla",
    href: "/sla",
    description:
      "SLA dashboard: breach counts, breach-by-department bar chart, trend line, active breach list.",
  },
  {
    page: "/evals",
    href: "/evals",
    description:
      "Agent quality: latest nightly eval run, pass-rate trend, per-category breakdown, failed scenario details.",
  },
  {
    page: "/audit",
    href: "/audit",
    description:
      "Full audit log of all PII reads, officer actions, consent grants, and guardrail events. Filter by actor, action, resource type.",
  },
  {
    page: "/try",
    href: "/try",
    description:
      "Interactive demo: speak in Odia / Hindi / English / Santali, watch the agent reason and respond in real time.",
  },
  {
    page: "/settings/profile",
    href: "/settings/profile",
    description: "Your officer profile (read-only). Contact your district admin to update.",
  },
  {
    page: "/settings/officers",
    href: "/settings/officers",
    description: "Manage officers in your district: add, activate/deactivate. Admin only.",
  },
  {
    page: "/settings/guardrails",
    href: "/settings/guardrails",
    description:
      "Tune conversation guardrails: max turns, cost cap, token cap, injection guard sensitivity. Admin only.",
  },
  {
    page: "/settings/keys",
    href: "/settings/keys",
    description:
      "Key status overview (JANMITRA_PII_KEY, Bhashini, Exotel, Anthropic). Values never shown. Admin only.",
  },
];

// ---------------------------------------------------------------------------
// Components
// ---------------------------------------------------------------------------

function ShortcutRow({
  keys,
  label,
}: {
  keys: string[];
  label: string;
}) {
  return (
    <div className="flex items-center justify-between border-b border-border-soft py-2.5 last:border-0">
      <span className="text-small text-text-primary">{label}</span>
      <div className="flex items-center gap-1">
        {keys.map((k) => (
          <KbdHint key={k}>{k}</KbdHint>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default async function HelpPage() {
  await requireOfficer();

  return (
    <Shell>
      <h1 className="text-h1 text-text-primary mb-8">Help</h1>

      {/* Keyboard shortcuts */}
      <section className="mb-10">
        <h2 className="text-h2 text-text-primary mb-4">Keyboard shortcuts</h2>
        <div className="grid grid-cols-2 gap-6">
          {SHORTCUT_GROUPS.map((group) => (
            <div
              key={group.title}
              className="rounded-md border border-border bg-bg-surface px-4 py-2"
            >
              <h3 className="text-h3 text-text-muted mb-1 pt-2">{group.title}</h3>
              <div>
                {group.shortcuts.map((s) => (
                  <ShortcutRow key={s.label} keys={s.keys} label={s.label} />
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Where things live */}
      <section>
        <h2 className="text-h2 text-text-primary mb-4">Where things live</h2>
        <div className="rounded-md border border-border bg-bg-surface">
          {LOCATION_HINTS.map((hint) => (
            <div
              key={hint.href}
              className="flex items-start gap-4 border-b border-border-soft px-4 py-3 last:border-0"
            >
              <span className="font-mono text-[12px] text-accent bg-[var(--accent-soft)] rounded-sm px-1.5 py-0.5 shrink-0 mt-0.5">
                {hint.page}
              </span>
              <span className="text-small text-text-secondary leading-relaxed">
                {hint.description}
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Support note */}
      <p className="mt-8 text-[12px] text-text-muted">
        JanMitra Admin — Phase 5 pilot build. For support, contact your district admin or the system
        team at{" "}
        <span className="font-mono text-text-secondary">support@janmitra.gov.in.odisha</span>.
      </p>
    </Shell>
  );
}
