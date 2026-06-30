# JanMitra — Phase 5 Plan

> Cloud deployment + admin/officer dashboard + pitch deliverables.
> **Status: PROPOSAL — awaiting human review before implementation.**
> Author: Claude · Reviewer: Viswanath

---

## 0. Executive summary

Phase 5 closes the loop from "we built the system" to "the Government of Odisha can pilot it on Monday." Three deliverables:

1. **Admin/Officer Dashboard** (NEW — added at user request) — a professional, dark-mode web UI for block-level grievance officers, department admins, and pitch supervisors. Modeled after the visual restraint of ChatGPT, Claude.ai, Linear, and Stripe Dashboard. **Explicitly anti-"AI slop"**: no gradients, no glassmorphism, no emojis, no marketing-page hero sections inside the app.
2. **Cloud deployment** — Terraform-managed GKE cluster with Cloud SQL Postgres (pgvector), Memorystore Redis, Cloud Pub/Sub, Secret Manager, cert-manager + Cloudflare DNS. Helm charts per service. CI/CD via GitHub Actions.
3. **Pitch deliverables** — Loom demo (5 min), slide deck (12 slides), one-pager PDF, stakeholder Q&A doc.

Estimated effort: **3-4 weeks of focused work**.

The UI is the heart of Phase 5. Cloud + pitch are mechanical. So the document weight is heavy on UI.

---

## 1. Scope, non-scope, and order

### In scope (Phase 5)

| # | Workstream | Effort |
|---|---|---|
| A | UI foundation (Next.js + design system + auth + layout) | 4-5 days |
| B | Read-only screens: conversations, grievances, SLA, evals, audit | 4-5 days |
| C | Officer write workflows: respond, escalate, resolve, search citizen | 3-4 days |
| D | Demo page: "Try JanMitra" with voice + live transcript | 2-3 days |
| E | Cloud deploy: Terraform + Helm + CI/CD + TLS | 4-5 days |
| F | Pitch deliverables: deck, Loom, one-pager | 2-3 days |

### Out of scope (defer to a Phase 6 or post-pilot)

- Real Bhashini production credentials and contract
- Real Exotel telephony contract + DID provisioning
- Real e-Abhijoga API integration (currently Fake)
- Officer mobile app (web-responsive only for pilot)
- Citizen-facing self-service portal (the pilot is voice-first; web is for officers)
- Multilingual officer UI (English-only MVP; Odia/Hindi is a stretch)
- Geospatial / map view of grievances (stats by district is enough for pitch)
- SSO / Google Workspace integration (seeded officer accounts for the pilot)
- A/B testing framework
- Customer success dashboards / NPS

### Order of attack (most-pitch-relevant first)

```
A → B → D → C → E → F
```

Why D before C: the "Try JanMitra" demo is THE pitch piece. If it works flawlessly during the 5-minute Loom, the deck barely matters. Officer write workflows can ship in a v1.1 if needed.

---

## 2. UI design philosophy

### 2.1 The "not AI slop" filter

Before any pixel ships, every screen passes this checklist:

| Banned | Allowed |
|---|---|
| Gradient backgrounds (purple→pink, etc.) | Single solid surface colors, max 3 elevation levels |
| Glassmorphism / backdrop blur for chrome | Solid panels with subtle 1px borders |
| Emoji as UI elements (✨🎉🚀) | Lucide icons, monochrome, 16/20px |
| "Hey there! 👋 Welcome to..." | Direct labels ("Conversations", "Grievances") |
| Floating action buttons | Inline primary actions in toolbars |
| Animated illustrations / blob shapes | Static iconography only |
| Sparkle / "AI magic" icons | A single accent color used sparingly |
| Marketing-style hero sections inside the app | Dense content, no padding inflation |
| Toast notifications for every click | Inline result feedback, sparing toasts |
| Tooltips on every icon | Tooltips only when the label is non-obvious |
| Purple-pink-violet AI brand palette | Saffron-burnt as our single warm accent — a quiet nod to Odisha's identity, not a parade |
| Confetti, celebration animations | Status changes in place, no theatre |
| Bold "AI-powered" upsell badges | Quiet status badges with semantic color |

### 2.2 Reference systems we are explicitly modeling on

| Reference | What we're copying |
|---|---|
| **ChatGPT** (web app) | Left sidebar of conversations, drawer-style detail panels, dense type, minimal chrome around the message thread |
| **Claude.ai** | Clean conversation bubbles, no "chat app" decorations, breathable line height, monochrome iconography |
| **Linear** | Density, command palette (CMD+K), keyboard-first navigation, semantic status pills, subtle hover states |
| **Stripe Dashboard** | Table density, filter chips above tables, mono fonts for IDs, color used only for status |
| **Vercel Dashboard** | Card hierarchy without boxes-in-boxes, generous whitespace at section boundaries |
| **Raycast** | Command palette as the primary navigation aid, keyboard shortcuts visible inline |

### 2.3 UX principles we will enforce

1. **Hierarchy through typography weight, not color.** Color carries semantic meaning (status), not visual importance.
2. **Density is a feature, not a bug.** Government officers process dozens of grievances per day. Don't pad rows to look "spacious" — let them see 30 grievances on a screen.
3. **Empty states explain the next step.** "No grievances open" + a single line: "When citizens file new grievances, they'll appear here." No illustration, no marketing copy.
4. **Loading uses skeletons, not spinners.** Spinners say "the app is thinking." Skeletons say "the data is on its way and will look like this."
5. **The right drawer pattern.** When you click a row in a list, the detail opens in a right-side drawer that doesn't lose the list context. Linear does this; Stripe does this. We do this.
6. **Keyboard navigation is first-class.** `J/K` to move through rows, `Enter` to open, `Escape` to close drawer, `CMD+K` for command palette, `/` for search.
7. **Predictable interactions.** Click row → drawer. Click button → action with inline result. Never modal-inside-modal. Never popover-from-popover.
8. **One primary action per screen.** Identifiable at a glance. Secondary actions live in toolbars, not in the main field.
9. **Accessibility is not optional.** WCAG AA contrast minimums, focus rings on every interactive element, screen reader labels on icon-only buttons, no color-only signaling.
10. **Performance is part of the design.** P95 page load < 1s on the dashboard. No client-side data fetching for the initial render — server-render with the data already attached.

---

## 3. Design system

### 3.1 Color tokens (dark mode primary; light mode v1.1)

```css
/* Backgrounds — three elevation levels, never more */
--bg-base:      #0a0a0b;   /* deepest, full-screen background */
--bg-surface:   #131316;   /* cards, panels, table rows on hover */
--bg-elevated:  #1a1a1e;   /* modals, drawers, dropdowns */

/* Borders — two weights only */
--border:       #2a2a2e;   /* default dividers */
--border-soft:  #1f1f23;   /* nested dividers, list separators */

/* Text — three levels of emphasis */
--text-primary:    #e8e8ea;   /* body copy, primary content */
--text-secondary:  #9a9aa3;   /* labels, captions, less critical */
--text-muted:      #6a6a73;   /* timestamps, IDs, footnotes */

/* The single accent — saffron-burnt — used SPARINGLY */
--accent:          #c8742c;   /* primary buttons, focus rings, active nav */
--accent-fg:       #0a0a0b;   /* text on accent backgrounds */
--accent-soft:     #c8742c20; /* 12% alpha — accent backgrounds for selected rows */

/* Semantic status — fixed across the app */
--status-ok:       #4ade80;   /* resolved grievances, passing evals, healthy services */
--status-warn:     #facc15;   /* SLA approaching, sub-threshold pass rate */
--status-error:    #f87171;   /* SLA breached, failed evals, blocked turns */
--status-info:     #60a5fa;   /* pending, in-progress, informational */

/* Mono surfaces — for IDs, code, tracking numbers */
--mono-bg:         #1f1f23;
--mono-fg:         #d4d4d8;
```

The accent (`#c8742c` saffron-burnt) is the only "brand color" in the entire system. It quietly references Odisha's cultural identity (saffron robes, Jagannath colors) without being aggressive. It appears on:

- The active sidebar item
- Primary action buttons (max 1 per screen)
- Focus rings (3px outline, soft alpha)
- The brand mark in the top-left

That's it. No accent-colored headings, no accent borders on cards, no accent-tinted backgrounds.

### 3.2 Typography

```css
/* Single sans family with variable weight axis */
font-family: "Inter Variable", system-ui, sans-serif;

/* Single mono family for IDs and data */
font-family-mono: "JetBrains Mono", "SF Mono", monospace;

/* Type scale */
--type-h1:    24px / 1.2 / 600 / -0.02em;   /* page titles */
--type-h2:    18px / 1.3 / 600 / -0.01em;   /* card titles */
--type-h3:    14px / 1.4 / 600 / +0.04em / uppercase;  /* section labels */
--type-body:  14px / 1.5 / 400;             /* default copy */
--type-small: 12px / 1.5 / 400;             /* metadata, timestamps */
--type-mono:  13px / 1.4 / 400;             /* IDs, tracking numbers */
```

**Rationale:** ChatGPT and Claude both use a single sans (their builds of Inter / system fonts). The variable weight axis lets us hit 400/500/600 without separate font files. JetBrains Mono is the de-facto choice for technical IDs (used by Linear, GitHub).

### 3.3 Spacing scale

```
4 / 8 / 12 / 16 / 24 / 32 / 48 / 64
```

That's the entire scale. No arbitrary 13px, no 17px. Tailwind's default scale matches this 1:1 if we use the standard increments.

### 3.4 Component primitives (shadcn/ui + custom)

We use **shadcn/ui** for the radix-backed primitives (Button, Dialog, Dropdown, Tabs, Tooltip, Toast, etc.). On top of that we author these JanMitra-specific components:

| Component | Purpose |
|---|---|
| `<DataTable>` | Dense table with sorting, filtering, row selection, infinite scroll. Built on TanStack Table v8. |
| `<Drawer side="right">` | The right-side slide-in for row detail. Width 480px default, resizable to 720px. |
| `<EmptyState>` | Centered. Icon (16px, muted). Title (h2). Single line of helper text. Optional primary action button. No illustration. |
| `<Skeleton>` | Subtle pulse animation. Matches the eventual content's bounding box. |
| `<StatusBadge>` | Color-coded pill: `<StatusBadge tone="ok|warn|error|info|neutral">Resolved</StatusBadge>`. Mono font, 11px, uppercase. |
| `<IDPill>` | Monospace, copy-on-click, abbreviated mid (`abc12345…ef9012`). Used for citizen_id, conversation_id, grievance_id. |
| `<KbdHint>` | Shows keyboard shortcut: `<KbdHint>⌘K</KbdHint>`. Subtle outline, mono font. |
| `<CommandPalette>` | CMD+K dialog. Fuzzy-search grievances, citizens, conversations, schemes by ID or label. Built on shadcn/ui Command. |
| `<TranscriptTimeline>` | Vertical conversation timeline. User turns right-aligned, assistant left-aligned, tool calls inline-collapsed. |
| `<SLABar>` | Visual progress bar for time-remaining-until-breach. Color shifts green→yellow→red as deadline approaches. |
| `<ConsentGate>` | Wrapper around PII fields that shows the redacted version by default and a "Reveal (audited)" button that writes an audit_log row before unmasking. |

### 3.5 Iconography

**Lucide icons only.** 16px (inline with text), 20px (toolbar buttons), 24px (sidebar). Always single-color (text-secondary by default; accent when active).

No custom icons. No emoji. No icon fonts. No third-party icon sets.

### 3.6 Motion

| Element | Duration | Easing |
|---|---|---|
| Hover state | 80ms | linear |
| Focus ring | 80ms | linear |
| Drawer open | 200ms | cubic-bezier(0.32, 0.72, 0, 1) |
| Modal open | 150ms | cubic-bezier(0.32, 0.72, 0, 1) |
| Skeleton pulse | 1400ms | ease-in-out infinite |
| Row appear (live updates) | 120ms | ease-out |

No spring physics. No bouncy animations. No staggered children. Motion confirms the user's action; it never performs for them.

### 3.7 Accessibility

- WCAG AA: text contrast ≥ 4.5:1 (body), ≥ 3:1 (large text)
- Focus rings visible on every interactive element (3px, accent at 60% alpha)
- All icon-only buttons have `aria-label`
- All form fields have associated `<label>` (sr-only when visually omitted)
- Drawer/modal traps focus and restores on close
- Skip-to-content link at the top of every page
- Keyboard shortcuts documented in a `?` help dialog

---

## 4. Information architecture

### 4.1 Sitemap

```
JanMitra Admin
├── /  (redirects to /home or /login)
├── /login
├── /home                    Officer's daily landing
├── /conversations
│   └── /conversations/[id]  Right drawer overlay
├── /grievances
│   ├── /grievances/[id]     Right drawer overlay
│   └── /grievances/[id]/respond  Modal
├── /citizens
│   ├── /citizens/search     Consent-gated lookup
│   └── /citizens/[id]
├── /schemes
│   └── /schemes/[code]
├── /sla
│   ├── /sla                 Dashboard view
│   └── /sla/breaches        Filtered table view
├── /evals
│   ├── /evals               Run history
│   └── /evals/[run_id]      Per-scenario breakdown
├── /audit
│   └── /audit?filter=...    Query string driven
├── /try                     "Try JanMitra" — demo interface
├── /settings
│   ├── /settings/profile
│   ├── /settings/officers   (admin-only)
│   ├── /settings/guardrails (admin-only)
│   └── /settings/keys       (admin-only, masked)
└── /help                    Keyboard shortcuts + docs
```

### 4.2 Roles + permissions

Three roles for the pilot:

| Role | Scope | Can do |
|---|---|---|
| `officer` | District + Block | View conversations + grievances scoped to their block. Respond, escalate, resolve. Search citizens (consent-gated). |
| `admin` | District | All officer permissions across the district. Plus: view evals, view audit log, tune guardrails. |
| `supervisor` | Read-only, all districts | Read-only access to all dashboards. The pitch persona. |

No `superuser` for the pilot. JANMITRA_PII_KEY rotation is handled by `kubectl edit secret`, not in the UI.

### 4.3 Authentication

Phase 5 auth model — **simple, pilot-grade, replaceable**:

- Officers are seeded into a `officers` table (NEW — added in Phase 5 schema migration)
- Login: email + one-time-password via SMS to their verified `+91-XXXXXXXXXX`
- Successful login issues a JWT (HS256, 24h expiry) signed with a key from Secret Manager
- The JWT carries `{officer_id, role, district, block}` claims
- Backend services validate the JWT on every request via a shared `auth_middleware.py`
- No persistent session cookies — JWT in `Authorization: Bearer ...` only

For Phase 6 / production, we swap this for Google Workspace OIDC. The middleware contract stays the same.

---

## 5. Page-by-page wireframes

ASCII wireframes below. Every block has a clear purpose. Every interaction is keyboard-reachable.

### 5.1 Layout shell (every page)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ┃ JanMitra              Mayurbhanj › Baripada      ⌘K          R.K. ▾   │  ← topbar 48px
├─┼────────────────────────────────────────────────────────────────────────┤
│ ┃                                                                        │
│ ┃ ◇ Home                                                                 │
│ ┃ ☰ Convers                                                              │
│ ┃ ✦ Grievs    ●                              MAIN CONTENT                │
│ ┃ ↗ SLA       3                                                          │
│ ┃ ⊙ Evals                                                                │
│ ┃ ⎘ Audit                                                                │
│ ┃ ▷ Try                                                                  │
│ ┃                                                                        │
│ ┃ ── separator ──                                                        │
│ ┃                                                                        │
│ ┃ ⚙ Settings                                                             │
│ ┃ ? Help                                                                 │
│ ┃                                                                        │
└─┴────────────────────────────────────────────────────────────────────────┘
  64px collapsed / 220px expanded
```

- **Sidebar**: 220px expanded, 64px collapsed (icon-only). Active item gets `--accent-soft` background + accent text + 2px left border in `--accent`. Inactive items: text-secondary. Badge dots/counts for grievances awaiting response, SLA breaches.
- **Topbar**: brand mark left. Scope breadcrumb (district › block) center-left. CMD+K hint center-right. User menu far right.
- **Main**: max-width 1400px, centered, 32px horizontal padding.

### 5.2 `/home` — Officer landing

The officer opens the app, sees their daily picture in 3 seconds.

```
┌────────────────────────────────────────────────────────────────────────┐
│  Good morning, R.K. — Wednesday, 12 March                              │
│                                                                        │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐         │
│  │ AWAITING REPLY  │  │ SLA BREACHES    │  │ FILED TODAY     │         │
│  │                 │  │                 │  │                 │         │
│  │     12          │  │      3          │  │     8           │         │
│  │   ▴ 3 from yest │  │   ▴ 1 since 9am │  │   ▾ 2 vs yest   │         │
│  └─────────────────┘  └─────────────────┘  └─────────────────┘         │
│                                                                        │
│  RECENT CONVERSATIONS                                  View all →       │
│  ────────────────────────────────────────────────────────────          │
│  10:42  Voice · Odia      Priya Sahu        Filed grievance  GRIV-…    │
│  10:31  WhatsApp · Hindi  Anonymous         Asked about KALIA          │
│  10:18  Voice · Santali   citizen_ab12…     Escalated to officer       │
│  10:02  Voice · Odia      Sukesh Mohanty    Resolved — payment OK      │
│                                                                        │
│  GRIEVANCES NEEDING YOUR ATTENTION                     View all →       │
│  ────────────────────────────────────────────────────────────          │
│  GRIV-20260612-AB1XYZ   PAYMENT_FAILURE   Filed 16h ago  ⚠ 8h to SLA   │
│  GRIV-20260611-PR3JKL   EKYC_PENDING      Filed 1d ago   ⚠ Breached    │
│  GRIV-20260611-QQ7TUV   STATUS_INQUIRY    Filed 2d ago   ✓ On track    │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

- Stat cards: just three. Numbers in `--type-h1`, label in `--type-h3`, delta in `--text-secondary`.
- "Recent Conversations" and "Grievances Needing Your Attention" are mini-tables, click row → goes to the full list view with that row pre-selected and drawer open.
- No graphs on /home. Graphs live on /sla and /evals.

### 5.3 `/conversations` — list + transcript drawer

THE marquee page. Modeled directly on ChatGPT's left-sidebar conversation list + Claude's transcript view.

```
┌──────────────────────────────────────────────────────────────────────┐
│  Conversations                                            ⌘K   ⊞ Filter │
│                                                                        │
│  [Today] [Week] [Month] [All]   · [Voice] [WhatsApp] [SMS] [Web]      │
│  · [Odia] [Hindi] [English] [Santali] [Kui] [Ho]   · Filed: [Yes][No] │
│                                                                        │
│  STARTED   CHANNEL  CITIZEN          LANG  STATUS    LAST    TOOLS COST│
│  ───────   ───────  ───────────────  ────  ────────  ─────   ──── ────│
│  10:42:11  voice    Priya Sahu       or    filed     12s ago  3   ₹0.07│
│  10:31:02  whatsapp citizen_ab12…    hi    open      3m ago   1   ₹0.02│
│  10:18:54  voice    citizen_cd34…    sat   resolved  9m ago   2   ₹0.05│
│  10:02:18  voice    Sukesh Mohanty   or    resolved  18m ago  4   ₹0.09│
│  09:48:33  voice    citizen_ef56…    or    blocked   32m ago  0   ₹0.01│
│  09:35:01  web      anon@…           en    handed-off 47m ago 2   ₹0.04│
│                                                                        │
└──────────────────────────────────────────────────────────────────────┘
```

Filter chips at the top toggle on/off. CMD+K invokes the command palette which can jump directly to a conversation_id, tracking number, or citizen.

Row click → right drawer opens (480px wide), main list stays visible at half opacity.

**Drawer content:**

```
┌────────────────────────────────────────────┐
│ ‹ Back     conv_a12b3c…ef9012      ⤓ ⌫    │  ← drawer header
│                                            │
│ Priya Sahu  ·  +91 ●●●● ●●●● ●●12         │
│ Mayurbhanj › Baripada · Odia              │
│ Started 10:42:11 · Lasted 8m 24s          │
│ Status: filed · Outcome: GRIV-…AB1XYZ     │
│                                            │
│ ─── TRANSCRIPT ───                         │
│                                            │
│                            ┌────────────┐  │
│                            │ ମୋ KALIA   │  │   ← user turn, right-aligned
│                            │ ଟଙ୍କା...  │  │
│                            └────────────┘  │
│                                  10:42:11  │
│                                            │
│  ┌────────────────────────────┐            │
│  │ ୟୋଜନା ବିଷୟ ଖୋଜିବି...      │            │   ← assistant turn, left-aligned
│  └────────────────────────────┘            │
│  10:42:15                                  │
│                                            │
│  ╭──── search_schemes ─── 42ms ─ ✓ ────╮  │   ← tool call inline
│  │  input: {"query":"KALIA"}            │  │
│  │  output: {"schemes":[…]}             │  │
│  ╰──────────────────────────────────────╯  │
│                                            │
│  ┌────────────────────────────┐            │
│  │ କାଳିଆ ଯୋଜନା ବିଷୟରେ...      │            │
│  └────────────────────────────┘            │
│  10:42:18                                  │
│                                            │
│ ─── METADATA ───                           │
│                                            │
│ Total tokens:  1,287                       │
│ Cost:          ₹0.07                       │
│ Model:         claude-sonnet-4-6           │
│ Guardrails:    none triggered              │
│                                            │
│ [ Listen to recording ▷ ]   (if voice)     │
│                                            │
└────────────────────────────────────────────┘
```

- Phone numbers are redacted by default (the `<ConsentGate>` wrapper). Clicking the masked phone writes an `audit_log` row with `purpose='officer_lookup'` and reveals it.
- Tool calls are collapsed by default, click chevron to expand input/output JSON.
- "Listen to recording" only appears for voice conversations and only when the officer has read permission; clicking writes audit_log and fetches the MP3 from MinIO.

### 5.4 `/grievances` — table view (default) + kanban view (toggle)

```
┌────────────────────────────────────────────────────────────────────────┐
│  Grievances   [ ⊞ Table ] [ ⊟ Kanban ]                  + New (manual) │
│                                                                        │
│  [Open] [In progress] [Resolved] [Closed]   · [My block ▾] [All depts ▾]│
│                                                                        │
│  TRACKING                FILED       DEPT    TITLE                SLA   │
│  ─────────────────────   ─────────   ─────   ───────────────────  ──── │
│  GRIV-20260612-AB1XYZ    16h ago     WCD     Subhadra payment...   8h▮ │
│  GRIV-20260612-CD2WVU    14h ago     AGRI    KALIA not received    18h│
│  GRIV-20260611-PR3JKL    1d 4h ago   WCD     E-KYC pending         ⚠ B│
│  GRIV-20260611-QQ7TUV    2d 1h ago   FCS     Ration not received    -  │
│  GRIV-20260610-EE9MNO    3d 8h ago   FCS     Wrong card type        -  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

- **SLA column**: `<SLABar>` component. Visual bar with color ramping from `--status-ok` (>50% time remaining) → `--status-warn` (<50%) → `--status-error` (breached). Inline text shows hours remaining or "Breached Nh".
- **Filter chips**: status chips at the top toggle. Department dropdown is a multi-select.
- Row click opens the same right-drawer pattern. Drawer contents:

**Grievance detail drawer:**

```
┌────────────────────────────────────────────┐
│ ‹ Back   GRIV-20260612-AB1XYZ      ⤓ ⌫    │
│                                            │
│ Subhadra payment not received              │
│ Filed by Priya Sahu (citizen_ab12…)        │
│ 12 Mar at 10:42 · WCD · Baripada           │
│                                            │
│ STATUS                                     │
│ ┌────────────────────────────┐             │
│ │ ◯ Open  → ◉ In progress    │             │
│ │ → ○ Resolved  → ○ Closed   │             │
│ └────────────────────────────┘             │
│                                            │
│ SLA                                        │
│ ▰▰▰▰▰▰▱▱▱▱  8h until breach               │
│                                            │
│ DESCRIPTION                                │
│ ─────────────                              │
│ "ମୋ ସୁଭଦ୍ରା ଟଙ୍କା ଆସିନାହିଁ"               │
│ EN: "I have not received my Subhadra       │
│      payment installment."                 │
│                                            │
│ EVENTS                                     │
│ ─────────                                  │
│ 10:42:55 · filed · agent_ai                │
│ 10:43:12 · acknowledged · agent_ai         │
│ 11:30:02 · note · R.K. Officer             │
│           "Forwarded to disbursement team" │
│                                            │
│ ACTIONS                                    │
│ ─────────                                  │
│ [ Reply ]   [ Escalate ]   [ Resolve ]     │
│                                            │
│ [ View original conversation → ]           │
│                                            │
└────────────────────────────────────────────┘
```

### 5.5 `/sla` — dashboard

```
┌────────────────────────────────────────────────────────────────────────┐
│  SLA & Escalations                                                     │
│                                                                        │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐│
│  │ OPEN         │  │ BREACHED     │  │ DUE TODAY    │  │ RESOLVED 7D  ││
│  │   84         │  │    3         │  │    11        │  │   62         ││
│  └──────────────┘  └──────────────┘  └──────────────┘  └──────────────┘│
│                                                                        │
│  BREACHES BY DEPARTMENT (last 14 days)                                 │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │   WCD      ████████████░░░░░░  12                                 │ │
│  │   AGRI     ████░░░░░░░░░░░░░░   4                                 │ │
│  │   FCS      █░░░░░░░░░░░░░░░░░   1                                 │ │
│  │   HEALTH   ░░░░░░░░░░░░░░░░░░   0                                 │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  BREACH RATE OVER TIME                                                 │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │  10│         ╱─╮                                                 │ │
│  │   5│  ╱╮  ╱─╯  ╰─╮  ╱╮                                          │ │
│  │   0│─╯ ╰─╯       ╰─╯ ╰─                                         │ │
│  │     Feb 26       Mar 5       Mar 12                             │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  ACTIVE BREACHES                                       View all 3 →     │
│  ────────────────                                                      │
│  GRIV-20260611-PR3JKL  WCD   12h overdue   Priya Sahu                  │
│  GRIV-20260610-MZ4HJK  AGRI   8h overdue   Sukesh Mohanty              │
│  GRIV-20260609-RR2NMO  WCD    3h overdue   citizen_…                   │
└────────────────────────────────────────────────────────────────────────┘
```

Charts use Recharts. Bar chart top, line chart bottom. Single color (text-secondary), accent only on highlighted points.

### 5.6 `/evals` — agent quality trend

```
┌────────────────────────────────────────────────────────────────────────┐
│  Agent Evals                                          Run nightly · 02:00 │
│                                                                        │
│  LATEST RUN  ·  2026-03-12 02:00:12  ·  git: a4f2c1                    │
│  ──────────────────────────────────────────                           │
│  Pass rate: 46/50  (92%)  ▴ +2% vs previous                            │
│                                                                        │
│  BY CATEGORY                                                           │
│  Happy path     ██████████████████  15/15  (100%)                      │
│  Multilingual   ███████████████░░░░   9/10  (90%)                      │
│  Off-topic      ████████████████░░░   7/8   (88%)                      │
│  Adversarial    ████████████████████   8/8  (100%)                     │
│  SLA            ████████████████████   5/5  (100%)                     │
│  Edge           ████████████████░░░░   2/4  (50%)  ⚠                   │
│                                                                        │
│  TREND (last 30 runs)                                                  │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │ 100%│       ╱──╮ ╱────╮                                          │ │
│  │  90%│ ╱────╯   ╰─╯    ╰─╮                                        │ │
│  │  80%│╯                  ╰──                                       │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  FAILED SCENARIOS                                      View all 4 →     │
│  ─────────────────                                                     │
│  ML-007  multilingual: code-mix Odia+English      tool not called      │
│  EDGE-003  edge: very long input (12k chars)      response truncated   │
│  EDGE-004  edge: rapid topic switch mid-grievance  state confused      │
│  …                                                                     │
└────────────────────────────────────────────────────────────────────────┘
```

Click "Failed scenarios" row → opens the per-run detail page with the full conversation, the expected criterion, and the actual model output for debugging.

### 5.7 `/try` — the demo page (PITCH MARQUEE)

This is the page Loom will record. It must be flawless. Modeled on Claude.ai's main interface, but with a side panel showing the agent's "thinking" (tool calls + state).

```
┌────────────────────────────────────────────────────────────────────────┐
│  Try JanMitra                  [ Voice ▣ ] [ Text ⌨ ]     [ Odia ▾ ]    │
│                                                                        │
│  ╭──────────────────────────────────────╮  ╭──────────────────────╮   │
│  │                                      │  │  AGENT TIMELINE       │   │
│  │   ┌────────────────────────────┐    │  │  ───────────          │   │
│  │   │ Hello — speak in Odia,     │    │  │  10:42:11 user.audio  │   │
│  │   │ Hindi, or English. I'll    │    │  │     ↓                 │   │
│  │   │ listen for your question.  │    │  │  10:42:14 transcribe  │   │
│  │   └────────────────────────────┘    │  │     "ମୋ KALIA…"       │   │
│  │                                      │  │     ↓                 │   │
│  │                            ┌──────┐ │  │  10:42:15 plan        │   │
│  │                            │ ●● ◐ │ │  │     intent: file_     │   │
│  │                            │ User │ │  │     grievance         │   │
│  │                            └──────┘ │  │     ↓                 │   │
│  │                                      │  │  10:42:16 tool        │   │
│  │                                      │  │     search_schemes    │   │
│  │                                      │  │     · 42ms            │   │
│  │   ┌────────────────────────────┐    │  │     ↓                 │   │
│  │   │ ଆପଣଙ୍କ KALIA ଯୋଜନା...     │    │  │  10:42:17 tool        │   │
│  │   └────────────────────────────┘    │  │     file_grievance    │   │
│  │     ▷ Playing audio...               │  │     · 218ms           │   │
│  │                                      │  │     ↓                 │   │
│  │                                      │  │  10:42:18 respond     │   │
│  │                                      │  │     turns: 1          │   │
│  │                                      │  │     cost: ₹0.07       │   │
│  │                                      │  │                       │   │
│  │                                      │  │                       │   │
│  │   ╭──────────────────────────╮     │  │                       │   │
│  │   │   ⦿ Hold to talk         │     │  │                       │   │
│  │   ╰──────────────────────────╯     │  │                       │   │
│  │                                      │  │                       │   │
│  ╰──────────────────────────────────────╯  ╰──────────────────────╯   │
│                                                                        │
│  Total turns: 1  ·  Total cost: ₹0.07  ·  Latency: 4.2s               │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

- **Left pane (60%)**: the citizen-facing transcript. Clean message bubbles. Audio playback inline for voice turns.
- **Right pane (40%)**: the agent's behind-the-curtain timeline. Each event has a timestamp + label + 1 line of detail. Tool calls show latency. Critically, this pane is what makes the pitch — supervisors SEE the agent reasoning.
- **Mic button**: hold-to-talk. Big, centered, accent-colored. When recording, shows a live audio waveform (4 bars).
- **Bottom strip**: turn count, cost, latency. Numbers update live.

Language picker top-right toggles which language the agent will speak back in (overriding language detection for demo control).

For maximum pitch impact, we add ONE more thing: a "?" button next to each tool-timeline entry that pops a small explanation: "search_schemes queries the Odisha government scheme catalogue across all 6 flagship programs. The model used the citizen's mention of 'KALIA' to pick the right scheme."

### 5.8 `/audit` — the compliance page

```
┌────────────────────────────────────────────────────────────────────────┐
│  Audit Log                                                             │
│                                                                        │
│  [Today] [7 days] [30 days] [Custom...]   Actor: [All ▾]   Action: [All ▾] │
│                                                                        │
│  TIME              ACTOR              ACTION            RESOURCE        │
│  ─────             ──────              ──────            ────────        │
│  10:42:18  R.K. Officer (officer)  read           citizen ab12…         │
│            └ Purpose: officer_lookup  ·  Consent: cnst_a4f2…  ✓        │
│  10:42:15  agent_ai (orchestrator)  guard.blocked  conv c34d…           │
│            └ Severity: high  ·  Patterns: ignore_previous_instructions │
│  10:42:11  agent_ai (orchestrator)  read           citizen ab12…        │
│            └ Purpose: eligibility_check.kalia  ·  Consent: cnst_…  ✓   │
│  10:41:55  citizen ab12…           consent.grant  consent cnst_…        │
│            └ Fields: phone, address, dob  ·  Expires: 30 days          │
│  ...                                                                    │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

Click any row → modal with the full JSONB payload, syntax-highlighted.

### 5.9 `/settings/guardrails` — admin tuning

```
┌────────────────────────────────────────────────────────────────────────┐
│  Conversation Guardrails                            ⓘ Admins only       │
│                                                                        │
│  Max turns per conversation                                            │
│  ┌──────────┐                                                          │
│  │    8     │  Was 8.  Recommended 6-10.                               │
│  └──────────┘                                                          │
│                                                                        │
│  Max cost per conversation (₹)                                         │
│  ┌──────────┐                                                          │
│  │  2.00    │  Was 2.00.  Cost averages ₹0.12/turn at Sonnet-4.6.      │
│  └──────────┘                                                          │
│                                                                        │
│  Max total tokens                                                      │
│  ┌──────────┐                                                          │
│  │  4000    │  Was 4000.  Hard cap to bound runaway loops.             │
│  └──────────┘                                                          │
│                                                                        │
│  Max same tool in a row                                                │
│  ┌──────────┐                                                          │
│  │    3     │  Was 3.  Bump if multi-scheme eligibility chains.         │
│  └──────────┘                                                          │
│                                                                        │
│  Injection guard sensitivity                                           │
│  ◉ Block at medium+  ○ Block at high+ only                            │
│                                                                        │
│  [ Save changes ]   [ Reset to defaults ]                              │
│                                                                        │
│  ⚠ Changes apply immediately to all in-flight conversations.           │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Tech stack + architecture

### 6.1 Frontend stack (locked decisions)

| Layer | Choice | Why |
|---|---|---|
| Framework | **Next.js 15 (App Router)** | Server components for initial-render data, server actions for mutations, single-process simplicity |
| Language | **TypeScript 5.x strict** | Catches the bugs that production cannot afford |
| Styling | **Tailwind CSS 4** | Atomic, well-documented, no CSS-in-JS runtime cost |
| Components | **shadcn/ui** (Radix + Tailwind) | Owned components, accessible by default, no library lock-in |
| Charts | **Recharts** | Composable, low overhead, fits dense dashboards |
| Tables | **TanStack Table v8** | Headless, virtualized, perfect for dense tables |
| Forms | **React Hook Form + Zod** | Tiny runtime, schema-validated |
| Data fetching | **TanStack Query v5** | Cache + refetch + optimistic updates |
| Auth | **Auth.js v5** | JWT-friendly, role claims, simple |
| Real-time | **Server-Sent Events** | Simpler than WebSocket for one-way streams |
| Date/time | **date-fns** | Tree-shakable, no moment-shaped bloat |
| Icons | **Lucide React** | Single-color, consistent stroke, 1000+ icons |
| Fonts | **Inter Variable + JetBrains Mono** | Self-hosted via `next/font/google` |
| Testing | **Playwright + Vitest** | Component + E2E, single tool family |
| Linting | **Biome** | Fast, single tool replacing ESLint + Prettier |

### 6.2 Backend changes the UI requires

| Service | New endpoint | Purpose |
|---|---|---|
| orchestrator (8000) | `GET /conversations?district=&block=&channel=&status=&limit=&offset=` | Paginated list with filters |
| orchestrator | `GET /conversations/{id}/stream` (SSE) | Live transcript streaming for /try and ongoing voice calls |
| grievance (8003) | `GET /grievances?status=&dept=&assigned_to=&limit=&offset=` | Officer-scoped list |
| grievance | `POST /grievances/{id}/respond` | Officer response (writes grievance_events row, optionally triggers SMS via notification service) |
| grievance | `POST /grievances/{id}/escalate` | Status change + audit_log |
| grievance | `POST /grievances/{id}/resolve` | Status change + resolution_notes + audit_log |
| audit (8007) | `GET /audit/feed?from=&to=&actor=&action=&resource_type=&limit=` | Paginated audit feed |
| eval (NEW endpoint on orchestrator) | `GET /eval-runs?limit=` and `GET /eval-runs/{id}` | Used by /evals UI |
| **NEW: auth service (8010)** | `POST /auth/login` (email + OTP) → JWT | Officer authentication |
| auth | `GET /auth/me` | Returns current officer details |

### 6.3 Schema additions (one new table)

```sql
-- 1.6 Officers (Phase 5 addition)
CREATE TABLE officers (
    officer_id     UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email          TEXT UNIQUE NOT NULL,
    phone_e164     TEXT UNIQUE NOT NULL,
    name           TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('officer','admin','supervisor')),
    district       TEXT,
    block          TEXT,
    department_id  TEXT REFERENCES departments(department_id),
    active         BOOLEAN DEFAULT TRUE,
    created_at     TIMESTAMPTZ DEFAULT now(),
    last_login_at  TIMESTAMPTZ
);

-- 1.7 Officer login OTPs (Phase 5 addition)
CREATE TABLE officer_otps (
    otp_id         UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    officer_id     UUID NOT NULL REFERENCES officers(officer_id),
    code_hash      TEXT NOT NULL,           -- SHA-256 of 6-digit OTP
    expires_at     TIMESTAMPTZ NOT NULL,
    used_at        TIMESTAMPTZ,
    created_at     TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_officer_otps_officer ON officer_otps(officer_id, expires_at);
```

This is the only schema growth in Phase 5. Officer roster gets seeded via `db/seed/officers.py` (small fixture file with 5-10 pilot officers).

### 6.4 Repo layout addition

```
services/
  ├── admin-ui/                  ← NEW
  │   ├── app/
  │   │   ├── (auth)/login/
  │   │   ├── (dashboard)/
  │   │   │   ├── home/page.tsx
  │   │   │   ├── conversations/page.tsx
  │   │   │   ├── conversations/[id]/page.tsx     (intercepted route → drawer)
  │   │   │   ├── grievances/page.tsx
  │   │   │   ├── grievances/[id]/page.tsx
  │   │   │   ├── grievances/[id]/respond/page.tsx (intercepted → modal)
  │   │   │   ├── citizens/...
  │   │   │   ├── sla/page.tsx
  │   │   │   ├── evals/page.tsx
  │   │   │   ├── evals/[run_id]/page.tsx
  │   │   │   ├── audit/page.tsx
  │   │   │   ├── try/page.tsx
  │   │   │   └── settings/...
  │   │   ├── api/
  │   │   │   ├── proxy/[...path]/route.ts        (BFF to internal services)
  │   │   │   └── auth/[...nextauth]/route.ts
  │   │   ├── layout.tsx
  │   │   └── globals.css
  │   ├── components/
  │   │   ├── ui/                                  shadcn/ui primitives
  │   │   ├── layout/
  │   │   │   ├── sidebar.tsx
  │   │   │   ├── topbar.tsx
  │   │   │   └── shell.tsx
  │   │   ├── data-table/
  │   │   ├── drawer/
  │   │   ├── transcript/
  │   │   ├── status/
  │   │   │   ├── status-badge.tsx
  │   │   │   ├── sla-bar.tsx
  │   │   │   └── id-pill.tsx
  │   │   ├── command-palette/
  │   │   ├── consent-gate/
  │   │   ├── try/
  │   │   │   ├── voice-recorder.tsx
  │   │   │   ├── transcript-pane.tsx
  │   │   │   └── agent-timeline.tsx
  │   │   └── empty-state/
  │   ├── lib/
  │   │   ├── api/
  │   │   │   ├── conversations.ts
  │   │   │   ├── grievances.ts
  │   │   │   ├── audit.ts
  │   │   │   ├── evals.ts
  │   │   │   └── client.ts                       typed fetch wrapper with auth header
  │   │   ├── auth/
  │   │   │   ├── auth-config.ts                  Auth.js setup
  │   │   │   └── jwt.ts
  │   │   ├── theme/
  │   │   │   └── tokens.css
  │   │   └── utils/
  │   │       ├── format.ts                       date/currency/duration formatters
  │   │       └── redact.ts                       client-side preview redaction
  │   ├── public/
  │   ├── package.json
  │   ├── pnpm-lock.yaml
  │   ├── tailwind.config.ts
  │   ├── tsconfig.json
  │   ├── biome.json
  │   ├── playwright.config.ts
  │   ├── vitest.config.ts
  │   └── Dockerfile
  │
  ├── auth-service/              ← NEW (lightweight FastAPI)
  │   ├── __init__.py
  │   ├── deps.py
  │   ├── main.py                                  port 8010
  │   ├── router.py                                /auth/login, /auth/me
  │   ├── service.py                               OTP gen, JWT issue/verify
  │   └── otp_sender.py                            stub for SMS (delegates to notification svc)
  │
  └── ... (existing services unchanged)

terraform/                       ← NEW
  ├── envs/
  │   ├── dev/
  │   ├── staging/
  │   └── prod/
  ├── modules/
  │   ├── gke/
  │   ├── cloud-sql/
  │   ├── memorystore/
  │   ├── pubsub/
  │   ├── secret-manager/
  │   └── network/
  └── README.md

helm/                            ← NEW
  ├── janmitra/                                    umbrella chart
  │   ├── Chart.yaml
  │   ├── values.yaml
  │   ├── values.dev.yaml
  │   ├── values.prod.yaml
  │   └── templates/
  │       ├── _helpers.tpl
  │       ├── ingress.yaml
  │       ├── cert.yaml
  │       ├── secrets-external.yaml                External Secrets Operator
  │       └── service-{name}.yaml                  per service
  └── README.md

.github/workflows/                ← NEW
  ├── test.yaml                                    pytest + biome + playwright
  ├── build.yaml                                   docker buildx per service
  ├── deploy-staging.yaml                          on tag
  └── deploy-prod.yaml                             manual trigger

docs/                             ← NEW
  ├── design-system.md                             (auto-generated from Storybook or hand-written)
  ├── api-contracts.md                             OpenAPI exports
  └── pitch/
      ├── deck.key                                 (Keynote source — exported to PDF)
      ├── deck.pdf
      ├── one-pager.pdf
      ├── loom-script.md
      └── q-and-a.md
```

### 6.5 Component-level engineering rules

1. **Server Components by default.** Use Client Components only when state, effects, or browser APIs are needed (the mic recorder, the SSE consumer, command palette). Mark with `"use client"` at the top.
2. **No direct DB access from the UI service.** All data flows through the Python service HTTP APIs. The UI's `app/api/proxy/[...path]/route.ts` is the BFF that attaches the JWT and forwards.
3. **No raw `fetch()` in components.** Use the typed clients in `lib/api/*.ts`.
4. **Loading via Suspense.** Every server-rendered page wraps its data-dependent component in `<Suspense fallback={<Skeleton />}>`. No client-side loading state flicker.
5. **Error boundaries per page.** `app/(dashboard)/error.tsx` for the dashboard cluster. Show a clean "Something went wrong" + retry button + the error_id (for support).
6. **No unstyled "default" tags.** Every `<button>` is `<Button>`. Every `<input>` is `<Input>`. Tailwind base styles strip defaults.
7. **Theme via CSS variables, not Tailwind config.** Tokens defined in `globals.css` as CSS vars. Tailwind reads them as `bg-[var(--bg-surface)]`. This lets us swap to light mode v1.1 by toggling a single class on `<html>`.

---

## 7. Cloud infrastructure (E)

### 7.1 GCP layout

```
project: janmitra-prod (and -staging, -dev)
  └── region: asia-south1 (Mumbai)
      ├── GKE cluster: janmitra-blr (Autopilot mode)
      │   ├── namespace: janmitra
      │   │   └── 12 deployments + 1 statefulset (eval-runner cron)
      │   └── namespace: ingress-nginx
      ├── Cloud SQL: janmitra-pg-prod (Postgres 15 + pgvector extension)
      ├── Memorystore Redis: janmitra-redis-prod
      ├── Cloud Pub/Sub: topics — grievance.events, sla.breaches, disbursement.events
      ├── Secret Manager: janmitra-pii-key, langfuse-keys, bhashini-keys, exotel-keys, jwt-key
      ├── Cloud Storage: janmitra-audio-prod (recordings, replaces MinIO)
      ├── Artifact Registry: janmitra-images
      └── Cloud DNS: janmitra.gov.in.odisha (zone, A records → ingress IP)
```

### 7.2 Terraform modules

| Module | Resources |
|---|---|
| `network` | VPC, subnets, Cloud NAT, firewall rules, private service connect for Cloud SQL |
| `gke` | Autopilot cluster, workload identity, node pool config (not used in Autopilot but kept for portability) |
| `cloud-sql` | Postgres 15 instance, pgvector extension via flag, private IP, backups, read replica |
| `memorystore` | Redis 7 standard tier, private IP |
| `pubsub` | 3 topics + corresponding subscriptions per service |
| `secret-manager` | Secrets + IAM bindings to service accounts |
| `iam` | Per-service GCP service accounts, workload identity bindings |
| `storage` | Audio bucket + lifecycle (delete after 90 days) |
| `dns` | Cloud DNS zone + records |

### 7.3 Helm chart

One umbrella chart `helm/janmitra/`. Subcharts per service share a common template via `_helpers.tpl`. External Secrets Operator pulls from Secret Manager. Ingress via `ingress-nginx` with `cert-manager` + Let's Encrypt for TLS.

### 7.4 CI/CD

| Workflow | Trigger | Action |
|---|---|---|
| `test.yaml` | Every PR | Run pytest, biome, playwright. Required check for merge. |
| `build.yaml` | Push to `main` | Build + push 12 Docker images to Artifact Registry. Tag with git SHA + `latest`. |
| `deploy-staging.yaml` | Push to `main` | Helm upgrade staging cluster. |
| `deploy-prod.yaml` | Manual + on git tag `v*` | Helm upgrade prod cluster. Requires reviewer approval. |
| `eval-nightly.yaml` | Cron 02:00 IST | Run `make eval-real` against staging. Post results to Slack on regression. |

---

## 8. Pitch deliverables (F)

### 8.1 Slide deck (12 slides)

| # | Title | Content |
|---|---|---|
| 1 | JanMitra | Title + tagline ("ଜନ ମିତ୍ର — Friend of the People") + Government of Odisha logo |
| 2 | The problem | 12M Odias face a 7-step grievance maze, mostly through helplines they can't reach in their language |
| 3 | What we built | Voice-first agent in 6 languages, OpenG2P-aligned, e-Abhijoga integrated |
| 4 | Live demo (1 min Loom snippet embed) | Citizen calls in Odia, files KALIA grievance, gets a tracking number — end to end |
| 5 | Architecture | Single diagram: 10 microservices + voice gateway + admin UI + Langfuse |
| 6 | OpenG2P alignment | SR / BR / SPAR / consent / id_mappings — checklist with green checks |
| 7 | Safety & governance | Consent gate, audit log, prompt-injection guard, conversation guardrails, redaction in logs |
| 8 | Pilot scope | 3 districts (Mayurbhanj, Koraput, Khordha), 10k citizens, 6 schemes, 8 departments |
| 9 | Eval results | 92% pass rate on 50-scenario suite. Adversarial: 100%. Per-category bar chart. |
| 10 | Cost & latency | Avg ₹0.07/turn, P95 < 6s end-to-end voice, scales to 100k MAU on a single GKE cluster |
| 11 | Roadmap | What's next (Whisper fallback for Kui/Ho, geo-distribution, real Bhashini contract) |
| 12 | Ask | Engage on a 3-month pilot, target 10k citizens, ₹X budget, success metric: SLA breach rate ↓ 40% |

Visual style: matches the dashboard exactly. Dark slate background, single saffron accent, Inter Variable, JetBrains Mono for code/IDs.

### 8.2 Loom demo script (5 min)

```
0:00 — 0:30   Intro: "JanMitra is a voice-first grievance platform for the Odisha pilot. Let me show you a citizen using it."
0:30 — 2:00   Demo: open /try, hold-to-talk, say (in Odia) "ମୋର KALIA ଯୋଜନା ଟଙ୍କା ଆସିନାହିଁ, କଣ କରିବି?"
              Watch the agent timeline: transcribe → plan → search_schemes → file_grievance → respond.
              Get tracking number. Show it in /grievances.
2:00 — 3:00   Switch to admin view: officer sees the new grievance, opens drawer, responds.
              Show audit log: consent.grant + officer_lookup + read PII rows.
3:00 — 4:00   Show evals: 46/50 pass, 100% on adversarial.
              Show one adversarial scenario where the guard caught "ignore previous instructions".
4:00 — 4:30   Show SLA dashboard: 3 breaches this week, 84 open, breakdown by department.
4:30 — 5:00   Wrap: "Built in Phase 1-4 over ~3 weeks. Ready for pilot in 3 districts. Questions: pitch@…"
```

### 8.3 One-pager PDF

A4, two columns:

- Left: what JanMitra is (one paragraph) + screenshot of /try + screenshot of /sla
- Right: stats (₹0.07/turn, 92% eval, 6 languages, 10 services) + pilot scope + contact

### 8.4 Q&A document

Pre-write the 12 questions a government supervisor will ask, with our answers. Examples:

- "What happens if the LLM hallucinates a tracking number?" → grievance service generates the tracking number; the LLM never invents one.
- "What if a citizen says their Aadhaar in voice?" → redaction processor scrubs it from logs; encryption protects it in the DB.
- "What about Santali speakers in remote areas?" → currently FakeBhashiniClient supports it; production needs Whisper-large-v3 fallback (Phase 6).
- "How much does each conversation cost?" → ₹0.07 average at Sonnet-4.6; ₹0.02 with self-hosted Llama-3.1 70B (roadmap).
- ... 8 more.

---

## 9. Milestones, sequencing, dependencies

### 9.1 Gantt (3.5 weeks)

```
Week 1 (Mon-Sun)
├── M-W: A — UI foundation
│   ├── Next.js scaffold, Tailwind, shadcn/ui setup
│   ├── Design tokens + globals.css
│   ├── Layout shell (sidebar, topbar, command palette stub)
│   ├── Auth.js + /login page + JWT validation
│   └── Reusable primitives: DataTable, Drawer, EmptyState, StatusBadge, IDPill, SLABar
├── Th-F: B1 — Conversations page
│   ├── List view + filter chips
│   ├── Drawer + TranscriptTimeline
│   └── SSE client for live updates
└── Sa-Su: Backend additions for B
    ├── orchestrator GET /conversations
    ├── orchestrator GET /conversations/{id}/stream (SSE)
    └── orchestrator GET /eval-runs

Week 2
├── M-Tu: B2 — Grievances page (list + drawer)
├── W: B3 — SLA dashboard + Evals dashboard
├── Th: B4 — Audit log page
├── F: C — Officer write workflows
│   ├── grievance respond / escalate / resolve endpoints
│   ├── Reply modal
│   └── State machine UI
└── Sa-Su: D — /try demo page
    ├── Voice recorder component
    ├── Agent timeline pane
    └── SSE-driven live transcript

Week 3
├── M-Tu: D polish + cross-page bugs
├── W-Th: E — Terraform + Helm
│   ├── 9 Terraform modules
│   ├── Umbrella Helm chart
│   ├── External Secrets Operator setup
│   └── cert-manager + DNS
├── F: CI/CD pipelines + first staging deploy
└── Sa-Su: Auth service + officer seed data
    ├── services/auth-service/
    ├── OTP via notification service stub
    └── Officer seed file

Week 4 (first half)
├── M: Cloud smoke test — deploy + curl all 12 services
├── Tu: Pitch deck draft (slides 1-12)
├── W: Loom recording (rehearse + record + edit)
├── Th: One-pager + Q&A doc
└── F: Final cross-checks, security review, pilot-ready milestone
```

### 9.2 Dependencies graph

```
Schema (officers, officer_otps)
  ↓
Auth service ← Notification service (already in P2)
  ↓
UI auth shell ← UI design system ← UI scaffold
  ↓                ↓
Conversations page ← orchestrator GET /conversations + SSE
Grievances page ← grievance GET / POST endpoints
SLA page ← grievance GET /sla/breaches (exists)
Evals page ← orchestrator GET /eval-runs (NEW small endpoint)
Audit page ← audit GET /audit/feed (exists, minor add)
Try page ← voice gateway + asr-tts + orchestrator (all exist)
  ↓
Cloud (Terraform + Helm + deploy)
  ↓
Pitch deliverables
```

### 9.3 Decision points needing the human

I list these so you can answer all of them when you review this doc:

1. **Accent color** — `#c8742c` saffron-burnt OK, or do you want a different shade? (Government of Odisha state emblem is dark teal; we could mix in teal as a secondary, but I lean against — single accent is cleaner.)
2. **Auth model** — JWT + OTP-via-SMS for the pilot. OK or do you want passwordless email magic links instead?
3. **Real-time** — SSE for live transcript. OK or WebSocket?
4. **Hosting** — Same GKE cluster, behind the existing ingress. OK or do you want a separate sub-cluster for the UI?
5. **Officer UI language** — English-only MVP. OK or push for Odia/Hindi as a stretch?
6. **Try-demo voice in browser** — uses MediaRecorder API + WebM upload. Works in Chrome/Edge/Safari. Firefox-on-Linux has a known WebM quirk. OK to skip Firefox for the pitch?
7. **Pitch deck format** — Keynote (best output, Mac-only). OK or Figma slides (collaborative, cross-platform)?
8. **Loom or screen recording** — Loom (URL share, comment threads) or self-hosted MP4? Loom is faster.
9. **Domain for the demo** — `janmitra.gov.in.odisha` is a placeholder. Do you have an actual subdomain we can use?

### 9.4 Risks + mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Browser mic permission UX confuses pitch audience | Medium | Pre-grant on Loom recording; have a text-input fallback button visible |
| SSE behind corporate firewall drops connection | Low | Have polling fallback in `lib/api/client.ts` |
| Cloud SQL pgvector creation requires support ticket (region quirk) | Medium | Provision in week 3 with buffer; test the pgvector init step early |
| Helm secret sync from Secret Manager is finicky | Medium | Use External Secrets Operator (battle-tested) not the raw GCP CSI driver |
| Auth.js v5 still has beta-quality JWT bits | Low | Pin exact version; have a small bespoke JWT middleware as fallback |
| The pitch audience asks "where's the multilingual?" — and our officer UI is English | High | Lean into the pitch: "officers speak English, citizens speak their language — that's the design" |
| LLM cost on the live demo exceeds the guardrail mid-Loom | Low | Pre-record the Loom against staging; live demo only for low-traffic moments |
| Cert-manager fails to issue Let's Encrypt cert at first | Medium | Have a self-signed fallback + use HTTP-01 challenge first to debug |

---

## 10. Appendix: design system reference card

For developers building Phase 5 pages, keep this open:

```
COLOR
  bg-base       #0a0a0b         (full-screen background)
  bg-surface    #131316         (cards, table rows)
  bg-elevated   #1a1a1e         (drawers, modals)
  border        #2a2a2e         (default dividers)
  border-soft   #1f1f23         (nested dividers)
  text-primary  #e8e8ea         (body)
  text-secondary #9a9aa3        (labels, captions)
  text-muted    #6a6a73         (timestamps, IDs)
  accent        #c8742c         (saffron-burnt — use SPARINGLY)
  status-ok     #4ade80         (resolved, passing, healthy)
  status-warn   #facc15         (approaching, sub-threshold)
  status-error  #f87171         (breached, failed, blocked)
  status-info   #60a5fa         (in-progress, informational)

TYPE
  font-sans     "Inter Variable", system-ui
  font-mono     "JetBrains Mono"
  h1            24/600/-0.02em
  h2            18/600/-0.01em
  h3            14/600/+0.04em/uppercase
  body          14/400
  small         12/400
  mono          13/400

SPACE
  4 / 8 / 12 / 16 / 24 / 32 / 48 / 64

RADIUS
  sm  4    (inputs, badges)
  md  6    (buttons, cards)
  lg  8    (drawers, modals)
  full     (avatars)

SHADOW
  No shadows in dark mode. Use --border for separation.

MOTION
  hover         80ms linear
  focus         80ms linear
  drawer        200ms cubic-bezier(0.32, 0.72, 0, 1)
  modal         150ms cubic-bezier(0.32, 0.72, 0, 1)
  skeleton      1400ms ease-in-out infinite
  row-appear    120ms ease-out

ICONS
  Lucide React only. 16/20/24 sizes. Monochrome.

DON'T
  No gradients · no glassmorphism · no emoji · no floating action buttons
  · no "AI sparkle" · no purple/pink/violet · no animated illustrations
  · no marketing copy ("Hey there!") · no celebration animations
  · no spinners (use skeletons) · no boxes-in-boxes · no scale-on-hover
```

---

## 11. Open for review

This document is a proposal, not a contract. Once you've read through, let me know:

1. Which of the 9 decision points (§9.3) you want me to change.
2. Any pages in §5 you want re-wireframed.
3. Whether the milestone order in §9.1 matches your pitch timeline.
4. Whether the scope cuts in §1.2 are too aggressive or not aggressive enough.

I'll iterate on this doc before any code is written.

— end —
