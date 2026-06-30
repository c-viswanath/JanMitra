# JanMitra Admin UI

Officer-facing dashboard for the JanMitra grievance + government-services platform.
Built for the Odisha 3-district pilot: Mayurbhanj, Koraput, Khordha.

## Running locally

```bash
pnpm install
pnpm dev      # → http://localhost:3001
```

## Environment variables

Copy `.env.local.example` to `.env.local` and fill in:

| Variable | Default | Purpose |
|---|---|---|
| `NEXTAUTH_SECRET` | — | Required. HS256 signing key for JWT sessions. Generate with `openssl rand -base64 32`. |
| `NEXTAUTH_URL` | `http://localhost:3001` | Full URL of this app (for OAuth callbacks). |
| `AUTH_URL` | `http://localhost:8010` | auth-service base URL. |
| `ORCHESTRATOR_URL` | `http://localhost:8000` | orchestrator base URL. |
| `GRIEVANCE_URL` | `http://localhost:8003` | grievance-service base URL. |
| `AUDIT_URL` | `http://localhost:8007` | audit-service base URL. |
| `ASR_TTS_URL` | `http://localhost:8008` | asr-tts-service base URL. |
| `VOICE_GW_URL` | `http://localhost:8009` | voice-gateway base URL. |
| `SOCIAL_REGISTRY_URL` | `http://localhost:8001` | social-registry-service base URL. |
| `SCHEME_URL` | `http://localhost:8002` | scheme-service base URL. |

## Design system

See `PHASE5_PLAN.md §3` at repo root for the full design token reference.

Key rules:
- Single accent color `#c8742c` (saffron-burnt). Use sparingly.
- Three background elevation levels: `bg-base`, `bg-surface`, `bg-elevated`.
- Typography hierarchy via weight, not color. Color carries only semantic meaning (status).
- Lucide icons only. 16/20/24px. Monochrome.
- No gradients, no glassmorphism, no emoji UI elements.

## Architecture

```
app/
  (auth)/login/        Two-step login: email → OTP → JWT
  (dashboard)/         Auth-gated layout with sidebar + topbar
    home/              Officer daily landing (stats + recent activity)
    conversations/     Full conversation list + transcript drawer
    grievances/        Grievance table + status workflow drawer
    sla/               SLA dashboard with Recharts
    evals/             Agent eval run history + scenario breakdown
    audit/             Compliance audit log (paginated, filterable)
    try/               Demo interface: voice/text + agent timeline
    settings/          Officer profile + guardrail tuning (admin)
  api/
    auth/[...nextauth]/ Auth.js v5 handlers
    proxy/[...path]/    BFF proxy to backend services (attaches JWT)
    search/             Command palette fan-out search

components/
  ui/                  shadcn/ui primitives (Radix + cva + Tailwind)
  layout/              Sidebar, Topbar, Shell
  data-table/          TanStack Table v8 wrapper with keyboard nav
  status/              StatusBadge, IDPill, SLABar
  consent-gate/        PII reveal with audit write
  command-palette/     CMD+K fuzzy search
  empty-state/         Empty state pattern
  skeleton/            Skeleton loader (no spinners)
  kbd-hint/            Keyboard shortcut display

lib/
  api/                 Typed fetch clients for each backend service
  auth/                Auth.js config + server-side helpers
  hooks/               useCommandPalette, useHotkey
  utils/               cn (clsx+twMerge), format (date/INR/duration/redact)
```

## Keyboard shortcuts

| Key | Action |
|---|---|
| `⌘K` / `Ctrl+K` | Open command palette |
| `/` | Open command palette (when not in input) |
| `J` / `↓` | Move focus to next row in table |
| `K` / `↑` | Move focus to previous row in table |
| `Enter` | Open row detail drawer |
| `Esc` | Close drawer / palette |

## Tech stack

Next.js 15 App Router · TypeScript 5 strict · Tailwind CSS 3.4 · shadcn/ui (Radix) ·
TanStack Query v5 · TanStack Table v8 · Recharts · Auth.js v5 · React Hook Form + Zod ·
Lucide React · date-fns · cmdk · sonner · Biome lint/format · Vitest + Playwright
