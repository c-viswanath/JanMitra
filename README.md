# JanMitra

**Mo Bhasa, Mo Adhikara — My Language, My Right**

JanMitra is an OpenG2P-aligned, **voice-first** grievance and government-services
platform. A citizen speaks in their own language — Odia, Hindi, English, Bengali,
Telugu, Urdu, Santali, Kui or Ho — over a phone call, the browser mic, or a kiosk.
An agentic orchestrator transcribes the speech, classifies intent, calls tools
across a fleet of microservices to search schemes, check eligibility, file
e-Abhijoga grievances and track SLAs, then replies with synthesized speech in the
same language — end-to-end in a few seconds.

It ships with two state pilots out of the box:

- **Odisha** — Subhadra, KALIA, BSKY, Khushi, Akankshya, OSFSS (districts: Mayurbhanj, Koraput, Khordha)
- **Telangana** — Rythu Bandhu, Rythu Bima, Aarogyasri, KCR Kit, Kalyana Lakshmi, Dalit Bandhu, Aasara, Vidya Kanuka, Gruha Jyothi, 2BHK (districts: Hyderabad, Warangal, Nalgonda)

> **This is a working prototype / pilot.** All citizen data is **synthetic** and
> generated locally — no real PII is shipped in this repository. See
> [Data & privacy](#data--privacy).

A full engineering write-up is in [`JanMitra-Technical-Document.pdf`](JanMitra-Technical-Document.pdf).

---

## Table of contents

- [What you can do with it](#what-you-can-do-with-it)
- [Architecture](#architecture)
- [Prerequisites](#prerequisites)
- [Quick start (OSS mode — no paid API keys)](#quick-start-oss-mode--no-paid-api-keys)
- [Start the services & UI](#start-the-services--ui)
- [Using JanMitra](#using-janmitra)
- [Run modes: OSS vs cloud](#run-modes-oss-vs-cloud)
- [Generating synthetic citizens](#generating-synthetic-citizens)
- [Tests, lint & types](#tests-lint--types)
- [Project layout](#project-layout)
- [Configuration reference](#configuration-reference)
- [Troubleshooting](#troubleshooting)
- [Data & privacy](#data--privacy)

---

## What you can do with it

- **Talk to the agent** in the browser (`/try`) by voice or text, pick a state
  (Odisha / Telangana) and a language, and watch the agent transcribe → plan →
  call tools → respond, live.
- **Search schemes** by natural-language query, scoped to a state.
- **Check eligibility** against declarative rules (e.g. Rythu Bandhu requires
  land ≤ 10 acres; Subhadra requires women aged 21–60 below an income cap).
- **File and track grievances** with SLA timers and escalation levels.
- **Browse an admin dashboard** — grievances, conversations, SLA overview, audit
  log, eval runs.

---

## Architecture

```
        Phone (Exotel/Twilio)  ·  Browser mic (WebRTC)  ·  Mo Seva Kendra kiosk
                                      │
                         Next.js BFF proxy (admin-ui :3001)
                                      │
                  voice-gateway :8009 ──► asr-tts :8008  (STT + TTS)
                                      │
                       orchestrator :8000  →  gpt-4o-mini
                  (intent → tools → response, multi-turn, guardrails)
                                      │
   ┌──────────────┬──────────────┬───────────────┬───────────────┬──────────────┐
 social-registry  scheme        grievance     beneficiary-reg.   spar / notif /
   :8001          :8002         :8003           :8004            audit / auth
                                      │
              PostgreSQL 15 (pgvector · pgcrypto · pg_trgm)  +  Redis 7
```

Eight OpenG2P-aligned backend services, a voice tier, and an agent orchestrator,
backed by Postgres and Redis. Full diagrams and the data model are in the
[technical document](JanMitra-Technical-Document.pdf) and `janmitra_schema.sql`.

---

## Prerequisites

You need a **macOS or Linux** machine with:

| Tool | Why | Install |
|---|---|---|
| **Docker Desktop** (running) | Postgres, Redis, Ollama, MinIO | <https://docs.docker.com/get-docker/> |
| **uv** | Python 3.12 env + deps | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **Node.js 20+** and **pnpm** | admin UI | `npm i -g pnpm` |
| **git** | clone | — |
| **~6 GB free disk** | OSS models (Ollama 7B + Piper + Whisper) | — |

> Python itself is managed by `uv` (pinned to 3.12 via `.python-version`) — you
> don't need a system Python.

---

## Quick start (OSS mode — no paid API keys)

This path runs **entirely on your laptop** with open-source models (Ollama
`qwen2.5:7b` for the LLM, faster-whisper for STT, Piper for TTS). No Anthropic,
OpenAI, Sarvam or Bhashini keys required.

```bash
# 1. Clone
git clone https://github.com/c-viswanath/JanMitra.git
cd JanMitra

# 2. Create your local env file (the defaults work as-is for OSS mode)
cp .env.example .env

# 3. Install Python deps
make install

# 4. Bring up infra (Postgres, Redis, Ollama, …) + run DB migrations
#    Docker Desktop must be running first.
make up

# 5. Download OSS models — one-time, ~4 GB, idempotent
make download-models

# 6. Seed both state catalogues, embeddings, 10k synthetic citizens,
#    officer accounts and 50 demo grievances
make demo
```

`make demo` seeds **both Odisha and Telangana** (the seed loader defaults to
`--state all`). To seed just one state:

```bash
uv run python -m db.seed.load_seed --state telangana   # or: odisha | all
```

> **First run is slow.** Ollama pulls ~4 GB and warms on first call; Whisper and
> Piper download their models on first use. Subsequent runs are fast.

---

## Start the services & UI

Open **two terminals**.

**Terminal 1 — the 11 backend microservices:**

```bash
make services
```

**Terminal 2 — the admin UI (Next.js):**

```bash
cd services/admin-ui
pnpm install        # first time only
pnpm dev            # serves http://localhost:3001
```

Then open <http://localhost:3001>.

---

## Using JanMitra

- **Login:** on `/login`, click **Demo login** — no OTP needed while
  `JANMITRA_AUTH_DEMO_MODE=1` (the default in `.env`).
- **Try the agent:** go to **`/try`**. Pick a **state** (Odisha or Telangana) and
  a **language** from the toolbar, then talk (mic) or type. Selecting Telangana
  switches the default language to Telugu and scopes scheme search to Telangana
  schemes.
- **Voice web demo (standalone):** <http://localhost:8009/voice/web-demo> — speak
  and hear the agent reply.
- **Dashboard:** browse `/grievances`, `/conversations`, `/sla`, `/audit`, `/evals`.

> The `/try` page speaks as a seeded demo citizen so the agent can call tools
> without asking for an ID. If you reseed and the hardcoded citizen no longer
> exists, set `NEXT_PUBLIC_DEMO_CITIZEN_ID` (in `services/admin-ui/.env.local`)
> to any `citizen_id` present in your `social_registry` table.

---

## Run modes: OSS vs cloud

JanMitra runs fully offline by default, and swaps in cloud providers via env flags.

| Capability | OSS default | Cloud (set keys in `.env`) |
|---|---|---|
| **LLM** | Ollama `qwen2.5:7b` (`JANMITRA_LOCAL_LLM=1`) | gpt-4o-mini (`JANMITRA_LOCAL_LLM=0` + `OPENAI_API_KEY`) |
| **Speech-to-text** | faster-whisper (`JANMITRA_VOICE_MODE=oss`) | Sarvam `saaras:v3` (`JANMITRA_ASR_BACKEND=sarvam` + `SARVAM_API_KEY`) |
| **Text-to-speech** | Piper (`JANMITRA_VOICE_MODE=oss`) | OpenAI / Bhashini |

For the best Indic-language voice quality (especially Odia, Telugu, Bengali),
use the cloud ASR path: set `JANMITRA_ASR_BACKEND=sarvam` and `SARVAM_API_KEY` in
`.env`. Get a key at <https://www.sarvam.ai>.

> **Cost note:** OSS mode is ₹0/turn (all local). Cloud Sonnet/Sarvam paths cost a
> few paise per turn — every LLM call is metered through `shared/clients/llm.py`.

---

## Generating synthetic citizens

The repo **does not ship** the generated citizen datasets (they're gitignored).
Regenerate them locally:

**Odisha** (uses Ollama for name flavor; run after `make up`):

```bash
uv run python -m db.synthetic.generate_citizens --count 10000 --seed 42
```

**Telangana** (no LLM required — curated Telugu/Urdu name lists). Two modes:

```bash
# (a) Write a CSV — safe to run on any machine, no DB needed.
#     Useful for generating on a beefy box and loading elsewhere.
uv run python -m db.synthetic.generate_telangana_citizens \
    --count 5000 --csv-out /tmp/ts_citizens.csv

# (b) Insert directly into Postgres (needs JANMITRA_DATABASE_URL + JANMITRA_PII_KEY)
uv run --env-file .env python -m db.synthetic.generate_telangana_citizens \
    --count 5000 --db
```

To load a CSV produced on another machine:

```bash
uv run --env-file .env python -m db.synthetic.load_citizens_csv --csv /path/to/ts_citizens.csv
```

All generated phone numbers use a synthetic range and all Aadhaar numbers are
deliberately checksum-invalid — they cannot collide with real identifiers.

---

## Tests, lint & types

```bash
make test          # pytest (Python)
make lint          # ruff
make typecheck     # mypy --strict

# Admin UI
cd services/admin-ui
pnpm lint          # biome
pnpm typecheck     # tsc --noEmit
```

---

## Project layout

```
JanMitra/
├── shared/                 # Pydantic models, DB/LLM/Redis clients, PII + observability
├── services/
│   ├── social_registry/    # OpenG2P Social Registry (:8001)
│   ├── scheme/             # programs + eligibility (:8002)
│   ├── grievance/          # e-Abhijoga grievances + SLA (:8003)
│   ├── beneficiary/        # Beneficiary Registry (:8004)
│   ├── spar/               # financial addresses + disbursements (:8005)
│   ├── notification/       # Redis Pub/Sub → SMS/WhatsApp (:8006)
│   ├── audit/              # audit log + SLA alerting (:8007)
│   ├── asr_tts/            # STT + TTS (:8008)
│   ├── voice_gateway/      # Exotel/WebRTC voice entry (:8009)
│   ├── auth/               # OTP/JWT (:8010)
│   ├── orchestrator/       # the agent: intent → tools → response (:8000)
│   └── admin-ui/           # Next.js dashboard + /try sandbox (:3001)
├── db/
│   ├── migrations/         # Alembic
│   ├── seed/               # departments, schemes, rules (Odisha + Telangana)
│   └── synthetic/          # synthetic citizen generators (datasets gitignored)
├── tests/                  # pytest + eval suite
├── docker-compose.yml      # local infra + services
├── Makefile                # all dev commands (run `make help`)
└── janmitra_schema.sql     # canonical data model
```

Run `make help` to list every available command.

---

## Configuration reference

The defaults in `.env.example` work out of the box for OSS mode. The flags you're
most likely to touch:

| Variable | Default | Purpose |
|---|---|---|
| `JANMITRA_PII_KEY` | dev key | Symmetric key for `pgp_sym_encrypt` of PII. **Change for any real use.** |
| `JANMITRA_LOCAL_LLM` | `1` | `1` = Ollama; `0` = cloud LLM |
| `JANMITRA_VOICE_MODE` | `oss` | `oss` = Whisper+Piper; `real` = Bhashini |
| `JANMITRA_ASR_BACKEND` | — | set `sarvam` for Sarvam STT |
| `JANMITRA_AUTH_DEMO_MODE` | `1` | `1` = one-click demo login, no OTP |
| `SARVAM_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | — | cloud provider keys |

---

## Troubleshooting

- **`make up` fails / "cannot connect to the Docker daemon"** — start Docker
  Desktop and wait until it's fully running, then retry.
- **Port already in use** — a previous run is still up. `make down` to stop
  containers; `make ps` to inspect; kill stray `uvicorn`/`next` processes.
- **First voice turn is slow or times out** — Ollama/Whisper/Piper are warming up
  on first use. Give the first call 10–30s; later calls are fast.
- **`qwen2.5:7b` not found** — run `make download-models` (or
  `make ensure-ollama-model`) and confirm the Ollama container is up.
- **Admin UI can't reach services** — make sure `make services` is running in its
  own terminal and all 11 services have bound their ports.
- **Reset everything** — `make nuke` drops containers + volumes (you'll reseed).

---

## Data & privacy

This project is built around OpenG2P privacy principles: PII is encrypted at rest
(`pgp_sym_encrypt`), every PII read passes a consent gate and writes an audit row,
and decrypted PII is never logged. **No real citizen data is included in this
repository** — the synthetic generators produce fake names, synthetic phone
ranges, and checksum-invalid Aadhaar numbers purely for local testing. Do not
load real PII into a development instance.

---

*JanMitra is a prototype pilot built for demonstration. It is not an official
Government of Odisha or Government of Telangana product.*
