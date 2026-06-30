# JanMitra — One-Pager

*A4 layout reference — export to PDF via pandoc or print directly from browser*
*Two-column layout: left 58%, right 38%, 4% gutter*
*Background: #0a0a0b · Text: #e8e8ea · Accent: #c8742c · Font: Inter Variable*

---

## LEFT COLUMN

### ଜନ ମିତ୍ର — JanMitra

**Voice-first grievance and government services, Odisha**

---

JanMitra lets any Odia citizen file a grievance, check a scheme entitlement, or ask about a payment
— in their own language, over a phone call, without visiting an office or navigating a website.
The citizen speaks; the system listens, classifies intent, calls the relevant government services,
and responds with a tracking number and an explanation. The entire interaction takes under 5 seconds.
No helpline queue. No literacy requirement. No travel.

The platform is built on the OpenG2P reference architecture: a Social Registry for citizen identity,
a Beneficiary Registry for scheme enrollments, a SPAR financial address layer for disbursement
tracking, and a consent-first audit system for every data access. Ten microservices, 21 database
tables, 136 automated tests, all aligned to the standards the World Bank and CDPI have defined for
India's digital public infrastructure. The system was not built around OpenG2P; it was built on it.

Safety and compliance are structural, not add-ons. Every PII field is encrypted at rest with
`pgp_sym_encrypt`. No decrypted data appears in logs — a redaction processor scrubs Aadhaar,
phone numbers, and email from every structured log entry before it leaves the service boundary.
A prompt injection guard with 20+ patterns blocks adversarial inputs before the LLM is even called.
Consent records gate every data read; the audit log is queryable in 3 seconds.

---

### Screenshots

**[Screenshot 1: /try page — Odia voice conversation with agent timeline visible]**

`/try` — The citizen demo interface. Left pane: the conversation transcript in the citizen's
language. Right pane: the agent's decision log with tool calls, latencies, and per-turn cost.
Every conversation is stored and searchable by officers.

---

**[Screenshot 2: /sla dashboard — four stat cards, department breach bar chart]**

`/sla` — The officer SLA dashboard. Open grievances, active breaches, and breach rate by
department for the last 14 days. Officers see exactly what needs attention before they open
a single grievance record.

---

## RIGHT COLUMN

### By the numbers

| Metric | Value |
|--------|-------|
| Languages | 6 (Odia, Hindi, English, Santali, Kui, Ho) |
| Microservices | 10 |
| Database tables | 21 |
| Automated tests | 136 (all passing) |
| Eval pass rate | 92% (46/50 scenarios) |
| Adversarial eval | 100% (8/8 blocked) |
| Avg cost per turn | ₹0.07 |
| P95 voice latency | 5.8s end-to-end |
| Estimated at 100k MAU | ~₹50,000/month total |

---

### Pilot scope

**Duration:** 3 months (July – September 2026)

**Districts:** Mayurbhanj · Koraput · Khordha

**Citizens:** 10,000 enrolled in Social Registry

**Schemes covered:**
- KALIA (farmer income support)
- Subhadra (women's economic empowerment)
- PDS (ration cards, food security)
- MGNREGS (rural employment)
- BSKY (health insurance)
- PMAY (housing)

**Success metric:** SLA breach rate down 40% vs. 14567 helpline baseline

---

### What the pilot requires

1. Nodal officer contacts per district
2. Subdomain for the pilot endpoint
3. Letter of intent for Bhashini + e-Abhijoga API access
4. Baseline data from 14567 helpline (breach rate, resolution time)

---

### Contact

Viswanath
`cvishwanath1417@gmail.com`

Built on OpenG2P · Powered by Anthropic Claude · Deployed on GKE

---

## DESIGN SYSTEM TOKENS (printer reference)

```
Background:   #0a0a0b  (print as near-black or white)
Surface:      #131316
Text:         #e8e8ea  (print as near-black)
Accent:       #c8742c  (saffron-burnt — prints as warm brown)
Status OK:    #4ade80
Status Warn:  #facc15
Status Error: #f87171
Font:         Inter Variable, system-ui
Mono:         JetBrains Mono
```

*For print: invert background to white (#ffffff), text to #111113, keep accent #c8742c unchanged.*
