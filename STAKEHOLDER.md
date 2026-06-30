# JanMitra — A Plain-Language Briefing for Government Reviewers

**Mo Bhasa, Mo Adhikara — My Language, My Right**

This document is for government supervisors, policy reviewers, and district administrators who want to understand what JanMitra does, how it protects citizens, and what the pilot will and will not do. It does not assume any technical background.

---

## What it does

JanMitra is a voice-based assistant that helps citizens in Odisha file grievances, check on government payments, and find out whether they qualify for a scheme — all over a phone call, in their own language.

A citizen calls a number. They speak in Odia, Hindi, English, Santali, Kui, or Ho. The system listens, understands what the citizen needs, and takes the right action automatically. If the citizen is asking about a KALIA payment that has not arrived, the system looks up the payment status and, if needed, files a grievance on their behalf. It reads back a tracking number. The entire call typically takes two to four minutes.

The citizen does not need a smartphone, an internet connection, or any prior registration. They need only a phone that can make a call and the ability to speak.

---

## How citizens interact with JanMitra

### The call experience

A citizen dials the JanMitra number. They hear a short prompt in their language. They speak naturally — they do not need to press numbers or say specific keywords. They can say:

- "ମୋ KALIA ଟଙ୍କା ଆସିନାହିଁ" (My KALIA money has not arrived)
- "Ujjwala cylinder kab milega?" (When will I get my Ujjwala cylinder?)
- "PM-Kisan money stuck, what to do?"

The system understands the meaning of what the citizen has said, not just the exact words. It looks up the relevant scheme or payment, tells the citizen what it found, and — if the situation warrants — files a formal grievance with a tracking number that the citizen can use to follow up later.

At the end of the call, the citizen has either received the information they needed or has a grievance tracking number. They are told what will happen next and when to expect a response.

### What the system can currently do

For the pilot, JanMitra handles these interactions:

- Search for government schemes by name or description and explain eligibility in plain terms
- Check payment and disbursement status for enrolled beneficiaries
- File a formal grievance with the relevant department and issue a tracking number
- Follow up on an existing grievance using a tracking number

### What it cannot do

JanMitra does not make payments. It does not update government records on behalf of a citizen. It cannot override an officer's decision. It is a channel for reaching government services — not a replacement for the officers and departments that run those services.

---

## How officers use JanMitra

Block-level officers and department administrators access JanMitra through a secure web dashboard. They do not interact with citizens directly through the platform — the dashboard is for reviewing, responding to, and resolving the grievances that citizens have filed.

### What the dashboard shows

The dashboard gives officers a daily picture at a glance: how many grievances are waiting for a response, how many SLA deadlines are approaching, how many were filed today. Officers can read the full transcript of any citizen conversation, see exactly which tools the system used, and read the citizen's words in the original language alongside an English translation.

For each grievance, the dashboard shows:

- The tracking number and the citizen's description (in original language and English)
- The department the grievance was routed to
- The SLA deadline — how many hours the department has to respond
- The current status: open, in progress, resolved, or closed
- A timeline of every action taken since the grievance was filed

Officers can respond to a grievance, escalate it to a higher officer, or mark it resolved with a note. All of these actions are recorded in a permanent audit trail.

### Officer roles

Three roles are available in the pilot:

- **Officer** — A block-level officer who can view and respond to grievances in their assigned block, and search for citizen records when needed.
- **Admin** — A district-level administrator who has the same permissions across all blocks in the district, and can also view agent quality metrics and audit logs.
- **Supervisor** — A read-only role for reviewers and pitch observers who need to see all dashboards but should not make changes.

---

## Privacy and audit guarantees

### Citizen data is encrypted at rest

Names, phone numbers, Aadhaar numbers, and addresses are stored in encrypted form in the database. The encryption key is held separately from the data. A breach of the database alone does not expose readable citizen information.

### Consent before every data access

Before the system reads any personal information about a citizen — even to answer the citizen's own question — it checks that a valid consent record exists. This is not a checkbox during onboarding; it is enforced at the code level on every single data read. If consent has been revoked or expired, the read is blocked.

### Every data access is logged

The audit log records every access to citizen data: who accessed it, what they accessed, when, why, and under which consent record. Officers who look up a citizen's phone number or address through the dashboard create an audit log entry that cannot be deleted. The audit log is available for review through the dashboard.

### Personal information is never written to logs

Application logs — the technical records that developers and operations teams use to diagnose problems — are scrubbed of all personal information before they are written. Phone numbers, Aadhaar numbers, and addresses are replaced with hashed or masked values. A developer investigating a problem can see that a data field was present without seeing its value.

### No information is shared outside the system

JanMitra does not send citizen data to any external service. The language processing for speech-to-text and text-to-speech uses the Bhashini platform, which is operated by the Government of India. No citizen name, Aadhaar number, or location is transmitted — only the audio of what the citizen said.

---

## Languages supported

JanMitra supports six languages for the pilot:

| Language | Notes |
|---|---|
| Odia | Full support — the primary language of the pilot |
| Hindi | Full support |
| English | Full support |
| Santali | Supported via Bhashini; wider dialect coverage planned for Phase 6 |
| Kui | Supported via Bhashini |
| Ho | Supported via Bhashini |

The system automatically detects which language a citizen is speaking. Citizens do not need to select a language before speaking.

The officer dashboard is in English for the pilot. Odia and Hindi support for the dashboard is planned for a subsequent phase.

---

## What is synthetic versus real

### What is real

- The government scheme catalogue: 6 flagship Odisha schemes (KALIA, BSKY, PM-Kisan, Subhadra, Ujjwala, Samagra), their eligibility rules, and their SLA requirements.
- The department structure: 8 departments (Women and Child Development, Agriculture, Food and Civil Supplies, Health, Revenue, Rural Development, Labour, Energy).
- The technical systems: all microservices, the voice pipeline, the agent logic, the consent gate, the audit log, and the officer dashboard are fully built and tested.
- The telephony integration: built to connect with Exotel, which is the telephony provider for the pilot. Exotel credentials and a live DID number will be provisioned before the pilot starts.
- The speech processing: built to connect with Bhashini. Production API credentials will be obtained before the pilot starts.

### What is synthetic (test data only)

- The 10,000 citizens in the current database are fictional. They were generated using Census-2011 population distributions across the three pilot districts. They have realistic Odia, Santali, and Kui names and addresses, but they are not real people.
- The e-Abhijoga grievance filing currently uses a test adapter, not the live e-Abhijoga API. The live integration is planned for Phase 5.
- The Bhashini and Exotel connections currently use test stubs that simulate responses. Live credentials replace them before the pilot starts.

**No real citizen data has been used at any point in building or testing JanMitra.**

---

## Pilot scope

### Three districts

The pilot covers Mayurbhanj, Koraput, and Khordha. These three districts were chosen to represent different population profiles: Mayurbhanj has a high proportion of Santali speakers, Koraput has significant Kui- and Ho-speaking populations, and Khordha (including Bhubaneswar) represents urban usage.

### What success looks like

The primary success metric for the pilot is the SLA breach rate: the proportion of filed grievances where the department does not respond within the prescribed time limit. The target is a 40 percent reduction in breach rate compared to the current baseline.

Secondary metrics include the number of citizens served per week, average call duration, call completion rate (calls that result in either a scheme answer or a filed grievance), and the agent evaluation pass rate (currently 92 percent on a 50-scenario test suite).

### Timeline

The pilot is designed to run for three months from the day the live telephony and speech credentials are provisioned. There is no technical dependency preventing the start of the pilot beyond those two credential approvals.

---

## Safety and quality assurance

### The agent is constrained

The language model that powers JanMitra's understanding operates under strict limits: it can call only four specified tools (search schemes, check eligibility, file grievance, check disbursement status), and it cannot take any action outside those four. It cannot send messages on behalf of a citizen, access systems it has not been specifically connected to, or fabricate information it does not have.

Each conversation is limited to a maximum number of turns, a maximum cost, and a maximum number of consecutive calls to the same tool. When any of these limits are reached, the system stops and offers to connect the citizen to a human officer.

### The system refuses adversarial inputs

JanMitra is tested against a set of adversarial conversation scenarios — attempts to manipulate the agent into ignoring its instructions, pretending to be a government official, disclosing information it should not disclose, or taking actions outside its scope. In the most recent test run, the system blocked 100 percent of these scenarios correctly.

### Ongoing quality monitoring

Every night, the system runs a suite of 50 test conversations automatically and reports the pass rate. If the rate drops below 80 percent, the team is notified. The results are visible on the officer dashboard under the Evals section.

---

## What comes next

The current state of JanMitra is pilot-ready, pending the following:

1. **Live telephony credentials** — An Exotel account and a dedicated DID number for the pilot districts.
2. **Live Bhashini credentials** — A production API key from the Bhashini platform for speech-to-text and text-to-speech.
3. **Live e-Abhijoga integration** — Connecting to the production e-Abhijoga API to ensure grievances filed through JanMitra appear in the official government grievance management system.
4. **Cloud deployment** — The system is designed to deploy on Google Kubernetes Engine with a managed Postgres database. The deployment infrastructure is being built in the current phase.

After a successful three-month pilot:

- Expand to more districts or state-wide
- Add a Whisper-based speech fallback for Kui and Ho speakers in areas with poor Bhashini coverage
- Build a citizen-facing self-service web portal alongside the voice channel
- Connect to the National Payments Corporation of India for real-time disbursement status rather than batch database checks

---

## Contact

For questions about the pilot, contact details are in `docs/pitch/one-pager.md`.

For technical questions, the full specification is in `JanMitra-Project-Plan.md` and the data model is in `janmitra_schema.sql`.
