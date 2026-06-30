# JanMitra Odisha — Agentic Voice-First Grievance & Service Delivery Platform

> *"Mo Bhasa, Mo Adhikara"* — My Language, My Right.
>
> A production-grade, OpenG2P-aligned, multi-agent AI system that lets every Odia citizen access government services and file grievances by simply **speaking in Odia** (or Hindi, English, Santali, Kui, or Ho) over a phone call — no app, no internet, no literacy required.

---

## 1. The Problem (Why Odisha, Why Now)

Odisha has built one of India's most ambitious citizen-service stacks under the **5T framework** (Transparency, Technology, Teamwork, Time, Transformation):

- **Mo Seva Kendra / Odisha One** — ~400 services across departments
- **e-Abhijoga** — state grievance redressal portal with a unique tracking number
- **Mo Sarkar** — citizen feedback system (miss-call 14545)
- Flagship schemes: **Subhadra Yojana** (women), **KALIA** (farmers), **Biju Swasthya Kalyana Yojana** (health), **Khushi** (girl students), **Akankshya** (tribal students), **OSFSS** (food security)

But these systems share three structural gaps:

1. **Language**: Most portals require Odia *literacy* or English — excluding women, elderly, tribal populations (Santali, Kui, Ho speakers), and the ~26% of the state below the poverty line.
2. **Discovery**: A citizen rarely knows *which* of 400+ services applies to them, *which* department owns it, or *which* documents qualify.
3. **Follow-through**: Grievances are filed but not proactively tracked or escalated; SLA breaches go unnoticed until the citizen calls back.

**JanMitra** closes all three gaps with one **voice-first, multilingual, agentic AI layer** that sits *on top of* (not replacing) existing Odisha infrastructure — fully compliant with **OpenG2P**, **G2P-Connect**, and India Stack standards.

---

## 2. Why This is Pitch-Ready for Government

| Government Concern | How JanMitra Addresses It |
|---|---|
| Sovereignty of data | All PII stays in Odisha SDC; uses Bhashini (GoI sovereign AI); OpenG2P-compliant schemas |
| Existing systems | Sits *on top of* e-Abhijoga, Subhadra portal, KALIA portal — does not replace them |
| Linguistic inclusion | Native Odia + Santali + Kui + Ho + Hindi + English voice |
| Accessibility for non-literate citizens | Phone-call interface; no smartphone or app needed |
| 5T alignment | Transparency (audit trail), Technology (AI), Teamwork (cross-dept), Time (SLA tracking), Transformation (proactive outreach) |
| Cost predictability | Open-source stack; per-call cost ~₹2-4; cheaper than human call centre |
| Auditability | Every agent decision logged; explainable; consent-aware data sharing |

**Pilot proposal**: Start with **Subhadra Yojana grievances in 3 districts** (Mayurbhanj, Koraput, Khordha — chosen for tribal/rural/urban diversity), then expand.

---

## 3. Why Agentic (Not Just a Chatbot)

A citizen says: *"ମୋର ସୁଭଦ୍ରା ଟଙ୍କା ଆସିନାହିଁ, ଦୁଇ ମାସ ହେଲା"* ("My Subhadra payment hasn't arrived in two months").

The agent must:

1. Detect language (Odia)
2. Authenticate via Aadhaar-linked OTP
3. Look up the citizen in the **Social Registry** and **Beneficiary Registry**
4. Check **disbursement status** in the SPAR (Social Payments Account Registry)
5. Diagnose: failed NPCI mapping? E-KYC expired? Bank account dormant?
6. If diagnosable, guide the citizen through fix steps in Odia
7. If not, **file an e-Abhijoga grievance** against W&CD Department with the diagnostic context attached
8. Set SLA timer per Odisha Public Services Act, 2012
9. **Schedule a callback in Odia** once status changes or SLA breaches
10. Log every decision to the audit trail

This is multi-step reasoning + tool use + memory + conditional branching — the definition of an agent. A RAG chatbot cannot do this.

---

## 4. OpenG2P-Aligned Architecture

JanMitra mirrors the **OpenG2P reference architecture** so it slots cleanly into India's emerging DPI stack and is interoperable with national systems (DigiLocker, Aadhaar, MOSIP, NPCI).

### Core OpenG2P modules implemented

| OpenG2P Module | JanMitra Implementation |
|---|---|
| **Social Registry (SR)** | `social_registry` + `households` + `household_members` — demographic source of truth |
| **Beneficiary Registry (BR)** | `beneficiary_registry` — per-program enrolments, minimal PII |
| **PBMS (Program & Beneficiary Mgmt)** | `programs` + `eligibility_rules` + `entitlements` — scheme catalogue, rule engine |
| **SPAR (Social Payments Account Registry)** | `financial_addresses` — Aadhaar-to-bank/UPI mapping |
| **Verification Service** | `id_mappings` + Aadhaar OTP integration |
| **Disbursement** | `disbursements` table with NPCI/PFMS status tracking |
| **Consent / DEPA** | `consent_records` — granular, revocable data-sharing consent |

### Agentic layer (the new contribution)

- **LangGraph orchestrator** holding conversation state in Redis
- **Claude Sonnet** as planner; **Haiku / Gemini Flash** for classification
- Specialist agents as graph nodes:
  - `SchemeFinderAgent` — semantic search over scheme catalogue
  - `EligibilityCheckerAgent` — rule-engine evaluator
  - `GrievanceFilerAgent` — files into e-Abhijoga / department portals
  - `StatusTrackerAgent` — polls disbursement/grievance status
  - `EscalationAgent` — triggers next-level escalation on SLA breach
  - `CallbackAgent` — schedules proactive callbacks

### Voice layer

- **ASR/TTS**: [Bhashini](https://bhashini.gov.in) (sovereign, GoI-backed, 22 Indian languages including Odia, Santali) → Google Cloud Speech as fallback → self-hosted Whisper-large-v3 for tribal-language fallback
- **Telephony**: Exotel (Indian DC, good Odia voice quality) or Twilio
- **Streaming pipeline**: target end-to-end latency under 3 seconds

### Microservices (10 services)

1. `voice-gateway` — telephony webhooks, audio streaming
2. `asr-tts-service` — Bhashini wrapper, language detection
3. `orchestrator` — LangGraph agent, Redis state
4. `social-registry-service` — SR CRUD, household management
5. `beneficiary-registry-service` — BR CRUD, program enrolments
6. `scheme-service` — scheme catalogue, pgvector semantic search, eligibility rules
7. `grievance-service` — ticket CRUD, SLA tracking, e-Abhijoga adapter
8. `spar-service` — financial address mapping, disbursement status
9. `notification-service` — SMS / WhatsApp / IVR callbacks
10. `audit-service` — append-only decision log for explainability + RTI compliance

### Infrastructure (Google Cloud for the pilot; portable to NIC / Odisha SDC for production)

| Component | Pilot (GCP free tier) | Production (Odisha State Data Centre) |
|---|---|---|
| Kubernetes | GKE Autopilot | On-prem K8s (Rancher / OpenShift) |
| Stateless | Cloud Run | K8s deployments |
| Database | Cloud SQL Postgres + pgvector | Postgres HA on NIC infra |
| Async | Pub/Sub | Kafka / RabbitMQ |
| Storage | Cloud Storage | MinIO on SDC |
| Observability | Cloud Logging + Trace | Grafana + Loki + Tempo |
| LLM | Anthropic + Google APIs | Sarvam-1 / Krutrim self-hosted + cloud fallback |

---

## 5. Database Schema (OpenG2P-Style)

A complete PostgreSQL schema is shipped alongside this document as **`janmitra_schema.sql`**.

It contains **21 tables + 2 helper views** organised into 6 logical groups:

| Group | Tables |
|---|---|
| **Identity & Social Registry** | `social_registry`, `households`, `household_members`, `id_mappings`, `consent_records` |
| **Programs & Beneficiaries** | `departments`, `programs`, `eligibility_rules`, `beneficiary_registry`, `entitlements` |
| **Payments (SPAR)** | `financial_addresses`, `disbursements` |
| **Grievance Redressal** | `grievance_categories`, `sla_policies`, `grievances`, `grievance_events` |
| **Agent / Conversation** | `conversations`, `messages`, `agent_actions` |
| **Audit & Observability** | `audit_log`, `eval_runs` |

Highlights:

- All sensitive columns use `pgcrypto` for column-level encryption
- `consent_records` enforces DEPA-style granular consent before any cross-program data access
- `agent_actions` records every tool call with input, output, latency, cost, and reasoning trace — full explainability
- `id_mappings` supports multiple ID types (Aadhaar, ration card, voter ID, Mo Seva Kendra ID) per person
- JSONB fields (`eligibility_criteria`, `metadata`) allow low-code extensibility — new schemes added without schema changes
- Seed data included for Odisha context: 6 flagship schemes, 8 key departments, 3 pilot districts

---

## 6. Data Sources (Real, Public, Pilot-Ready)

| Source | Use |
|---|---|
| MyScheme.gov.in | ~500 central + state schemes (Playwright scrape) |
| Subhadra Yojana portal (subhadra.odisha.gov.in) | Pilot scheme, ~1 crore beneficiaries |
| KALIA portal | Farmer scheme, ~50 lakh beneficiaries |
| e-Abhijoga (gaodisha.gov.in) | Grievance category taxonomy, department mappings |
| data.gov.in | District/block/GP master data |
| Census 2011 + SECC | Household demographics for synthetic data generation |
| Bhashini ULCA | ASR/TTS for Odia, Santali, Hindi |

For pilot: **synthetic data** generated from Census patterns (no real PII) — 100,000 synthetic citizens across 3 districts.

---

## 7. Seven-Day Build Plan

### Day 1 — Foundations + OpenG2P Schema
- GCP project, billing alerts on free credits
- Provision Cloud SQL (Postgres 15 + pgvector + pgcrypto)
- Apply `janmitra_schema.sql`
- Generate **100K synthetic citizens** across Mayurbhanj / Koraput / Khordha using Census-derived distributions
- Scrape MyScheme + Subhadra + KALIA portals (~500 schemes) → embed with `intfloat/multilingual-e5-large` into pgvector
- Skeleton monorepo with FastAPI services, shared Pydantic models, Docker Compose

### Day 2 — Core Agent Loop
- LangGraph orchestrator with 4 tools: `search_schemes`, `check_eligibility`, `file_grievance`, `check_disbursement_status`
- Claude Sonnet as planner, Haiku for intent classification
- Conversation state in Redis (Memorystore)
- Text-only happy path end-to-end (Postman)

### Day 3 — Voice in Odia
- Bhashini account, test ASR/TTS for **Odia + Hindi + English**
- Exotel trial; webhook → `voice-gateway`
- Streaming pipeline: audio chunk → ASR → orchestrator → TTS → audio out
- Latency target under 3s end-to-end

### Day 4 — Microservices Split + Async
- Break monolith into the 10 services above
- Pub/Sub topics: `grievance.filed`, `sla.breached`, `disbursement.failed`, `callback.scheduled`
- Escalation worker as Cloud Run scheduled job (runs every 15 minutes)
- WhatsApp notifications via Meta Cloud API

### Day 5 — Safety, Guardrails, Audit
- Prompt-injection classifier (DeBERTa fine-tuned on a synthetic injection dataset)
- PII redaction (Presidio + custom Aadhaar/PAN/ration-card patterns)
- `audit_log` writes for every tool call
- Langfuse self-hosted for tracing
- Eval suite: **50 hand-written Odia/Hindi scenarios**, nightly regression run
- Consent gate: every cross-program data access checks `consent_records`

### Day 6 — Production Hardening
- Terraform for entire infra
- Helm charts per service
- HPA on orchestrator, circuit breakers on LLM calls
- Rate limiting (per phone number)
- Cost guardrails: per-conversation token budget, fallback to cheaper model on overflow
- Load test with Locust — 100 concurrent calls

### Day 7 — Demo + Pitch Polish
- Admin dashboard (Next.js): live conversations, ticket queue, SLA heatmap by district, scheme uptake funnel
- Public web demo (so officials without an Odia phone can try it)
- Architecture diagram (Excalidraw)
- **Pitch deck**: 10 slides for Government of Odisha — problem, solution, OpenG2P alignment, pilot plan, KPIs, cost, scale-up roadmap
- 5-min Loom: full citizen journey in Odia, grievance filed, SLA breach escalated, callback received
- README with one-command deploy

---

## 8. Government Pitch — Key Talking Points

### Pilot Scope (90 days, 3 districts)
- **Districts**: Mayurbhanj (tribal, Santali), Koraput (tribal, Kui), Khordha (urban, Odia/English)
- **Scheme focus**: Subhadra Yojana (highest grievance volume currently)
- **Channels**: Toll-free IVR number + WhatsApp + Mo Seva Kendra kiosk integration
- **Target**: 10,000 unique callers, 70% resolution at agent layer, under 24h SLA on filed grievances

### KPIs the government cares about
| KPI | Baseline | JanMitra Target |
|---|---|---|
| Avg time-to-resolution for Subhadra grievances | 30-45 days | under 14 days |
| % grievances resolved at first contact | ~15% | over 60% |
| Citizen satisfaction (Mo Sarkar feedback) | 3.2/5 | over 4.0/5 |
| Cost per grievance handled | ₹120 (call-centre) | under ₹15 |
| Linguistic coverage | Odia, English | + Santali, Kui, Ho, Hindi |
| Accessibility for non-literate citizens | Low | High (voice-only flow) |

### Why Government of Odisha should fund this
1. **Aligned with 5T**: Transparency (audit), Technology (AI), Teamwork (cross-dept), Time (SLA), Transformation (proactive outreach)
2. **Aligned with India Stack**: Aadhaar, DigiLocker, UPI, DEPA consent, Bhashini, OpenG2P
3. **Sovereign**: All data in Odisha SDC, no foreign cloud dependency in production
4. **Inclusive**: Reaches tribal and non-literate citizens currently excluded from digital governance
5. **Affordable**: Open-source stack; pilot under ₹50 lakh; scale-up linear in call volume
6. **Showcase-worthy**: First state-level OpenG2P + agentic AI deployment in India — global precedent

### Cost estimate (90-day pilot)
| Line item | Cost (₹) |
|---|---|
| Cloud (GKE + Cloud SQL + storage) | 4,00,000 |
| Bhashini ASR/TTS (free tier covers pilot) | 0 |
| LLM APIs (Claude + Gemini) | 8,00,000 |
| Telephony (Exotel) | 3,00,000 |
| Engineering (2 devs × 3 months) | 25,00,000 |
| Field operations + outreach | 5,00,000 |
| Evaluation + audit | 3,00,000 |
| **Total** | **~48,00,000** |

---

## 9. How This Maps to Every Job-Description Bullet

| JD Requirement | Where It Shows Up |
|---|---|
| Python + software engineering | 10 FastAPI services, typed, tested, async I/O |
| LLM APIs | Provider abstraction across Claude / OpenAI / Gemini |
| Transformer architectures & attention | Design doc on context-window strategy, summarisation policy, "lost in the middle" |
| Vector DBs & embeddings | pgvector + multilingual-e5 + hybrid (BM25 + dense) + reranker |
| PyTorch / Hugging Face | Fine-tune injection classifier; embed Odia/Santali on HF |
| Prompt engineering | Per-agent system prompts; few-shot examples retrieved by similarity; A/B testing |
| MLOps | Langfuse + MLflow + nightly eval + Artifact Registry versioning |
| Cloud & containers | GKE + Cloud Run + Cloud SQL + Pub/Sub + Docker + Helm + Terraform |
| AI safety & ethics | Consent gate, PII redaction, injection guard, full audit trail, explainability, RTI-ready |
| Ambiguous requirements | Citizen problems are literally ambiguous ("ମୋ କାମ ହେଲାନି") |
| Communication | Pitch deck, design doc, ADR log, Loom demo |

---

## 10. Repository Layout

```
janmitra/
├── services/
│   ├── voice-gateway/
│   ├── asr-tts/
│   ├── orchestrator/
│   ├── social-registry/
│   ├── beneficiary-registry/
│   ├── scheme-service/
│   ├── grievance-service/
│   ├── spar-service/
│   ├── notification-service/
│   └── audit-service/
├── shared/
│   ├── models/                  # Pydantic schemas aligned with OpenG2P
│   └── clients/                 # LLM provider abstraction
├── db/
│   ├── janmitra_schema.sql      # OpenG2P-aligned DDL
│   ├── seed/                    # Odisha-specific seed data
│   └── synthetic/               # Census-derived synthetic citizens
├── infra/
│   ├── terraform/
│   └── helm/
├── evals/
│   ├── scenarios.yaml           # 50 Odia/Hindi/English test cases
│   └── run_evals.py
├── frontend/
│   └── admin-dashboard/         # Next.js
├── scrapers/
│   ├── myscheme/
│   ├── subhadra/
│   └── kalia/
├── pitch/
│   ├── deck.pdf
│   └── one-pager.pdf
└── docs/
    ├── architecture.md
    ├── openg2p-alignment.md
    ├── safety-and-consent.md
    ├── adr/                     # Architecture Decision Records
    └── pilot-plan.md
```

---

## 11. First Move

Start with two parallel tracks on Day 1:
1. **Apply the schema** (`janmitra_schema.sql`) to a local Postgres and load synthetic data — this unblocks all downstream services.
2. **Scaffold the orchestrator** with LangGraph and one mock tool — this de-risks the agent loop, which is the highest-risk piece.

If both work by end of Day 2, the remaining five days are mechanical.

---

## 12. References

- OpenG2P Documentation — https://docs.openg2p.org
- G2P-Connect Specification — https://g2pconnect.global
- Bhashini Platform — https://bhashini.gov.in
- e-Abhijoga (Odisha) — https://www.gaodisha.gov.in
- Subhadra Yojana — https://subhadra.odisha.gov.in
- KALIA Scheme — https://kalia.odisha.gov.in
- 5T Initiative — https://5todisha.gov.in
- Odisha Public Services Act, 2012
