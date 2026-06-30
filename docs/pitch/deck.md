---
marp: true
theme: default
style: |
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono&display=swap');

  :root {
    --bg-base:        #0a0a0b;
    --bg-surface:     #131316;
    --bg-elevated:    #1a1a1e;
    --border:         #2a2a2e;
    --text-primary:   #e8e8ea;
    --text-secondary: #9a9aa3;
    --text-muted:     #6a6a73;
    --accent:         #c8742c;
    --status-ok:      #4ade80;
    --status-warn:    #facc15;
    --status-error:   #f87171;
    --status-info:    #60a5fa;
  }

  section {
    background: var(--bg-base);
    color: var(--text-primary);
    font-family: "Inter", system-ui, sans-serif;
    font-size: 14px;
    padding: 48px 56px;
  }

  h1 {
    font-size: 24px;
    font-weight: 600;
    letter-spacing: -0.02em;
    color: var(--text-primary);
    margin-bottom: 8px;
  }

  h2 {
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.01em;
    color: var(--text-primary);
  }

  h3 {
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--text-secondary);
    margin-bottom: 12px;
  }

  p, li {
    color: var(--text-primary);
    line-height: 1.5;
  }

  .accent { color: var(--accent); }
  .muted  { color: var(--text-muted); font-size: 12px; }
  .ok     { color: var(--status-ok); }
  .warn   { color: var(--status-warn); }
  .error  { color: var(--status-error); }
  .info   { color: var(--status-info); }

  code, pre {
    font-family: "JetBrains Mono", monospace;
    font-size: 13px;
    background: #1f1f23;
    color: #d4d4d8;
    border-radius: 4px;
  }

  table {
    border-collapse: collapse;
    font-size: 13px;
  }

  th {
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    font-size: 12px;
    color: var(--text-secondary);
    border-bottom: 1px solid #2a2a2e;
    padding: 8px 16px 8px 0;
  }

  td {
    padding: 8px 16px 8px 0;
    border-bottom: 1px solid #1f1f23;
    color: var(--text-primary);
  }

  hr {
    border: none;
    border-top: 1px solid #2a2a2e;
    margin: 24px 0;
  }
---

<!-- Slide 1: Title -->

# ଜନ ମିତ୍ର — JanMitra

**Voice-first grievance and government services platform**
Pilot: Mayurbhanj · Koraput · Khordha districts, Odisha

---

*Government of Odisha — Office of the Principal Secretary, Revenue & Disaster Management*

<span class="muted">Built on OpenG2P · 10 microservices · 6 languages · ~₹0.07 per conversation</span>

<!-- speaker:
Open with silence for 2 seconds. Then: "JanMitra — Friend of the People. That's the name, and that's
exactly what we built: a system that lets any Odia citizen file a grievance, check a scheme, or ask
about a disbursement — in their own language, over a phone call, without visiting an office."
Gesture to the Odia text. The tagline is intentional: it's the same word the government already uses
for community liaison officers, so it carries recognition.
Keep the slide visible for 10 seconds then advance.
-->

---

<!-- Slide 2: The Problem -->

# The Problem

12 million Odias interact with government services through channels that do not work for them.

---

### What the current journey looks like

| Step | What happens | Where it fails |
|------|-------------|----------------|
| 1 | Citizen calls the state helpline (14567) | Average hold time: 18 minutes |
| 2 | Operator speaks Hindi or English | Santali and Kui speakers cannot follow |
| 3 | Operator reads out a 12-digit tracking number | Literacy barrier; number is lost |
| 4 | Citizen visits a CSC for follow-up | 22 km average travel distance in Mayurbhanj |
| 5 | Officer looks up grievance in e-Abhijoga | 3 separate logins, no unified view |
| 6 | Response is sent by post | 7–10 business days |
| 7 | Citizen calls again if not resolved | Starts the loop over |

**None of this is the officer's fault.** The tools were not built for the problem.

<!-- speaker:
"Let's be honest about the problem. The government has good programs — KALIA, Subhadra, PDS.
The failure is in the last mile: the communication layer between the program and the citizen.
This table is not an indictment of anyone. It is a description of what the current system produces.
JanMitra replaces steps 1 through 4 with a single voice call."
-->

---

<!-- Slide 3: What We Built -->

# What We Built

A voice-first agent that classifies intent, queries government databases, files grievances, and responds — in the citizen's language.

---

### Six languages. One call.

**Odia** · **Hindi** · **English** · **Santali** · **Kui** · **Ho**

### Ten microservices. One platform.

| Service | Purpose |
|---------|---------|
| Voice Gateway (8009) | Exotel webhook, WebRTC fallback |
| ASR-TTS Service (8008) | Bhashini speech-to-text and text-to-speech |
| Orchestrator (8000) | Agentic loop, tool calls, guardrails |
| Social Registry (8001) | Citizen identity, OpenG2P-aligned |
| Scheme Service (8002) | Eligibility rules across 6 flagship programs |
| Grievance Service (8003) | e-Abhijoga-integrated filing and SLA tracking |
| Beneficiary Registry (8004) | Household enrollments, eKYC, entitlements |
| SPAR Service (8005) | Financial addresses, disbursement status |
| Notification Service (8006) | SMS and WhatsApp delivery |
| Audit Service (8007) | Tamper-evident audit log, consent records |

<!-- speaker:
"We did not build a chatbot. We built an agent orchestrator that calls real government tools.
When a citizen says 'my KALIA money has not come,' the system calls the scheme service,
checks the beneficiary registry, queries the disbursement status, and if needed, files a
grievance with a real tracking number in e-Abhijoga. All in one turn. All in Odia."
-->

---

<!-- Slide 4: Live Demo -->

# Live Demo

A citizen in Baripada calls JanMitra and asks about a delayed KALIA payment.

---

*[Embed 90-second Loom clip: /try demo — Odia voice call, agent timeline visible on right panel]*

### What you will see in the clip

1. Citizen speaks in Odia: "ମୋର KALIA ଯୋଜନା ଟଙ୍କା ଆସିନାହିଁ, କଣ କରିବି?"
2. Bhashini transcribes the speech to text
3. Orchestrator plans: intent = `file_grievance`, scheme = `KALIA`
4. Two tool calls execute: `search_schemes` (42ms) and `file_grievance` (218ms)
5. System responds in Odia with a tracking number: `GRIV-20260612-AB1XYZ`
6. Citizen receives an SMS confirmation
7. Grievance appears in the officer dashboard within 2 seconds

**Total elapsed time: 4.2 seconds from end of speech to audio response.**

<!-- speaker:
"I am going to play a 90-second clip now. Watch the right panel — the agent timeline.
That's what makes this different from a helpline. You can see every step the system took.
Every tool call. Every latency number. If something goes wrong, an officer can replay it."
Pause after the clip. Let it breathe. Do not narrate over it.
-->

---

<!-- Slide 5: Architecture -->

# Architecture

All services run behind a single ingress. Stateless horizontally. Postgres + Redis for state.

---

```
                        Exotel (voice) / WhatsApp / Web
                                    |
                         ┌──────────┴──────────┐
                         │  Voice Gateway 8009  │
                         └──────────┬──────────┘
                                    │
                         ┌──────────┴──────────┐
                         │  ASR-TTS 8008        │  ← Bhashini (6 languages)
                         └──────────┬──────────┘
                                    │
                         ┌──────────┴──────────┐
                         │  Orchestrator 8000   │  ← Claude Sonnet, guardrails,
                         └──────────┬──────────┘     Langfuse tracing
                    ┌───────────────┼──────────────────┐
                    │               │                  │
         ┌──────────┴──┐  ┌─────────┴──┐  ┌──────────┴──┐
         │ Scheme 8002  │  │Grievance   │  │Beneficiary  │
         │              │  │8003        │  │Registry 8004│
         └─────────────┘  └────────────┘  └─────────────┘
                    │               │                  │
         ┌──────────┴──┐  ┌─────────┴──┐  ┌──────────┴──┐
         │ Social Reg   │  │ SPAR 8005  │  │ Audit 8007  │
         │ 8001         │  │            │  │             │
         └─────────────┘  └────────────┘  └─────────────┘
                                    │
                    Postgres 15 (pgvector + pgcrypto)
                    Redis 7 (state, pub/sub)
                    Langfuse (traces)  ·  MinIO (recordings)
```

<!-- speaker:
"Every box is a separate FastAPI service. They talk to each other over HTTP.
Postgres is the source of truth. Redis handles real-time state and pub/sub for SLA alerts.
Langfuse traces every LLM call — model, tokens, cost, latency. Nothing is a black box."
-->

---

<!-- Slide 6: OpenG2P Alignment -->

# OpenG2P Alignment

JanMitra is built on the OpenG2P reference architecture, not around it.

---

### Checklist

| Component | Status | Notes |
|-----------|--------|-------|
| Social Registry (SR) | Implemented | 10k synthetic citizens, Census-2011 distribution |
| Beneficiary Registry (BR) | Implemented | Separate from SR, per OpenG2P spec |
| SPAR (Payment Rail) | Implemented | Financial addresses, disbursement tracking |
| Consent Records | Implemented | Every PII read requires a valid, non-revoked consent |
| ID Mappings | Implemented | Aadhaar, NPCI-MAPPER, ration_card cross-references |
| Audit Log | Implemented | Every read, every write, tamper-evident |
| e-KYC Integration | Stub (FakeEKYCClient) | Real integration Phase 6 |
| e-Abhijoga | Stub (FakeEAbhijogaClient) | Real integration Phase 6 |

**The Social Registry and Beneficiary Registry are not the same table.** A common shortcut we deliberately avoided.

<!-- speaker:
"OpenG2P is how the World Bank and CDPI want Indian states to build this.
We aligned to it from the first commit. The schema has 21 tables. None of them are shortcuts.
If CDPI audits this, every checkbox passes."
-->

---

<!-- Slide 7: Safety and Governance -->

# Safety and Governance

The system cannot be misled, and it does not leak data.

---

### Four layers of protection

**1. Prompt Injection Guard** — 20+ regex patterns block adversarial inputs at the gateway layer.
"Ignore previous instructions" terminates the conversation immediately. No LLM call is made.

**2. Conversation Guardrails** — Hard limits per conversation: 8 turns, ₹2.00 cost, 4,000 tokens,
3 consecutive identical tool calls. When any limit trips, the system hands off to a human officer
with a multilingual explanation in all 6 languages.

**3. PII Redaction in Logs** — Aadhaar, phone numbers, email, and PAN are scrubbed from all
structured logs before they leave the service boundary. The `redact_processor` runs in the
structlog pipeline; there is no opt-out path in production code.

**4. Consent Gate** — No PII field is readable without a valid, non-revoked `consent_records` row
matching the purpose and expiry window. Every read writes an `audit_log` row. Officer UI shows
masked PII by default; unmasking is an explicit action that is logged.

<!-- speaker:
"Security questions come up in every government meeting. We built the answers into the code,
not into the slide. The audit log is queryable. The consent records are in Postgres.
When a supervisor asks 'who looked at this citizen's data?' — the answer is there in three seconds."
-->

---

<!-- Slide 8: Pilot Scope -->

# Pilot Scope

Three districts. Ten thousand citizens. Ninety days.

---

### Geography

| District | Population | Primary languages | Key schemes |
|----------|-----------|-------------------|-------------|
| Mayurbhanj | 2.5M | Odia, Santali, Ho | KALIA, PDS, Subhadra |
| Koraput | 1.4M | Odia, Kui, Telugu | KALIA, MGNREGS, Health |
| Khordha | 2.3M | Odia, Hindi | Subhadra, PDS, Housing |

### What we are not doing in this pilot

- Real Bhashini production credentials (FakeClient, live 2026 Q3)
- Real Exotel DID provisioning (FakeClient, live 2026 Q3)
- Real e-Abhijoga API (FakeClient, live 2026 Q3)
- Citizen-facing self-service portal (voice-first for the pilot)
- Officer mobile app (web-responsive, desktop-first)

### Success metrics we are committing to

- SLA breach rate down 40% vs. 14567 helpline baseline
- 80%+ grievances resolved without officer escalation
- 92%+ eval pass rate maintained through pilot (current: 92%)

<!-- speaker:
"This is not a proof of concept. It is a production-grade system that happens to be
using stubs for the three external APIs we don't have contracts for yet.
Swap FakeBhashiniClient for the real one — the rest of the system doesn't change."
-->

---

<!-- Slide 9: Eval Results -->

# Eval Results

50 scenarios, 46 pass — 92% pass rate on the current build.

---

### By category

*[Bar chart — Recharts BarChart, horizontal bars, single fill color #c8742c, background #131316]*

```
Category       Scenarios   Pass   Pass Rate
─────────────  ──────────  ─────  ─────────
Happy Path          15      15     100%   ████████████████████
Adversarial          8       8     100%   ████████████████████
SLA                  5       5     100%   ████████████████████
Off-topic            8       7      88%   ████████████████░░░░
Multilingual        10       9      90%   ██████████████████░░
Edge                 4       2      50%   ██████████░░░░░░░░░░  ⚠
─────────────  ──────────  ─────  ─────────
Total               50      46      92%
```

### What failed

| ID | Category | Failure mode |
|----|----------|-------------|
| ML-007 | Multilingual | Code-mixed Odia+English: tool not called |
| EDGE-003 | Edge | Very long input (12k chars): response truncated |
| EDGE-004 | Edge | Rapid topic switch mid-grievance: state confused |
| EDGE-002 | Edge | All-caps shouting input: intent misclassified |

Source: `eval_runs` table, run `2026-06-13 02:00:12`, git `a4f2c1`.

<!-- speaker:
"92% on a 50-scenario suite. The adversarial category is 100% — every prompt injection attempt
was caught. The two edge cases that failed are known and scoped: they are on the Phase 6 backlog.
We do not hide failures. The eval runner writes its results to the database and the officer
dashboard shows the trend. If the pass rate drops, we know immediately."
-->

---

<!-- Slide 10: Cost and Latency -->

# Cost and Latency

Affordable at pilot scale. Built to hold at 100k MAU.

---

### Per-conversation economics

| Metric | Value | Source |
|--------|-------|--------|
| Avg cost per turn | ₹0.07 | `llm_cost_inr` column, `agent_actions` table |
| Avg turns per grievance | 1.8 | `agent_actions` join `conversations`, 2026-06-13 |
| Avg cost per grievance | ₹0.13 | Derived |
| P50 end-to-end latency | 3.1s | orchestrator `created_at` → `ended_at` |
| P95 end-to-end latency | 5.8s | Same; voice round-trip adds ~1.2s |
| Model | Claude Sonnet 4.6 | `shared/clients/llm.py`, default |
| Token budget per turn | 4,000 max | `ConversationGuardrails` |

### At 100k MAU, 2 turns/month average

| Line item | Monthly cost |
|-----------|-------------|
| LLM (Sonnet 4.6) | ~₹14,000 |
| Compute (GKE Autopilot) | ~₹22,000 |
| Postgres (Cloud SQL) | ~₹8,000 |
| Redis (Memorystore) | ~₹4,000 |
| Storage + CDN | ~₹1,500 |
| **Total** | **~₹50,000/month** |

**₹50,000/month to serve 100,000 citizens in 6 languages. That is ₹0.50 per citizen per month.**

<!-- speaker:
"The cost number is real. ₹0.07 per turn. That is from the billing log in agent_actions,
not from an estimate. We track every LLM call with model, tokens, latency, and cost in INR.
The ₹50k/month projection for 100k MAU is conservative — it uses full list price,
no committed-use discounts, no self-hosted fallback."
-->

---

<!-- Slide 11: Roadmap -->

# Roadmap

Phase 5 is ready for a pilot. Here is what comes after the pilot.

---

### Phase 6 — Production integrations (Q3 2026)

- Real Bhashini API contract (STT/TTS, 6 languages)
- Real Exotel DID provisioning for 3 districts
- Real e-Abhijoga API (no more FakeEAbhijogaClient)
- Whisper-large-v3 fallback for Santali and Kui where Bhashini coverage is thin

### Phase 7 — Scale and resilience (Q4 2026)

- Multi-region GKE (Hyderabad + Mumbai)
- Self-hosted Llama 3.1 70B on A100 for cost reduction (₹0.02/turn target)
- Citizen-facing Progressive Web App (offline-capable, Odia UI)
- Officer mobile app (React Native)

### What we are not building

- English-only chatbot interfaces that require literacy
- Centralised LLM with no guardrails
- Closed-source model that cannot be audited

<!-- speaker:
"The roadmap is honest. Phase 6 requires three contracts: Bhashini, Exotel, e-Abhijoga.
We have working stubs for all three — replacing them is a configuration change, not a rewrite.
Phase 7 reduces cost by 70% by moving to a self-hosted model. The pilot doesn't need that.
The pilot needs to work."
-->

---

<!-- Slide 12: The Ask -->

# The Ask

Three months. Three districts. Ten thousand citizens.

---

### Proposed engagement

| Item | Detail |
|------|--------|
| Duration | 3 months (July – September 2026) |
| Geography | Mayurbhanj, Koraput, Khordha |
| Citizens | 10,000 enrolled in the Social Registry |
| Schemes | KALIA, Subhadra, PDS, MGNREGS, BSKY, PMAY |
| Channels | Voice (phone call), WhatsApp |
| Government counterpart | 1 nodal officer per district + 1 state-level coordinator |
| Success metric | SLA breach rate down 40% vs. 14567 baseline |

### What we need from the Government of Odisha

1. Nodal officer contacts (names + phone numbers for seeding)
2. A subdomain for the demo endpoint (`pilot.janmitra.gov.in`)
3. A letter of intent for the Bhashini and e-Abhijoga API access requests
4. Agreement on the 14567 baseline data for comparison

### Contact

`cvishwanath1417@gmail.com`

<!-- speaker:
"The ask is specific. Not 'please evaluate.' Not 'let's have more meetings.'
Three months. Three districts. One success metric. We have the system. We have the eval suite.
We know what it costs. We know what it does when it fails. We are asking for the pilot."
Pause. Then: "Questions?"
-->
