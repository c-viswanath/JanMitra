"""initial schema — applies janmitra_schema.sql verbatim

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-11

Per CLAUDE.md section 2 (Hard rules): ``janmitra_schema.sql`` at the repo
root is the canonical data model. Pydantic models, ORM definitions, and
migrations must agree with the SQL — not the other way around.

To enforce that, this initial migration embeds the entire schema file
verbatim as ``SCHEMA_SQL`` and replays it statement by statement. If you
need to evolve the schema, update ``janmitra_schema.sql`` first and write
a follow-up migration that targets the delta. Do not paraphrase, reorder,
or rename anything in this file.

The statement splitter below understands:
  * line comments (``-- ...`` to end of line)
  * block comments (``/* ... */``, non-nested)
  * single-quoted strings, with ``''`` escapes
  * dollar-quoted strings (``$$ ... $$`` and ``$tag$ ... $tag$``)

asyncpg refuses to run multi-statement strings via ``execute``, which is
why we split rather than firing the whole blob at once.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ---------------------------------------------------------------------------
# CANONICAL SCHEMA — verbatim copy of /janmitra_schema.sql.
# Do NOT edit by hand. If the source schema changes, regenerate this block.
# ---------------------------------------------------------------------------
SCHEMA_SQL = r"""
-- ============================================================================
-- JanMitra Odisha — OpenG2P-Aligned PostgreSQL Schema
-- ============================================================================
-- Target:  PostgreSQL 15+
-- Extensions required:  pgcrypto, vector (pgvector), pg_trgm, uuid-ossp
--
-- Design notes:
--   * Mirrors OpenG2P reference modules: Social Registry, Beneficiary Registry,
--     PBMS, SPAR, Verification Service, Consent.
--   * G2P-Connect compatible field naming where applicable.
--   * Column-level encryption (pgp_sym_*) for PII at the application layer.
--   * JSONB used for extensibility (eligibility rules, metadata) so new schemes
--     can be added without DDL changes — matches OpenG2P's low-code philosophy.
--   * Seed data covers Odisha: 6 flagship schemes, 8 departments, 3 pilot
--     districts (Mayurbhanj, Koraput, Khordha), SLA policies aligned with the
--     Odisha Public Services Act, 2012.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- GROUP 1: IDENTITY & SOCIAL REGISTRY
-- ============================================================================

-- 1.1  Social Registry — demographic source of truth (PII)
CREATE TABLE social_registry (
    citizen_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    full_name_enc         BYTEA NOT NULL,                       -- encrypted
    full_name_odia        TEXT,                                 -- Odia script
    date_of_birth         DATE NOT NULL,
    gender                TEXT CHECK (gender IN ('M','F','O','U')),
    phone_enc             BYTEA,                                -- encrypted
    phone_hash            TEXT,                                 -- SHA-256 for lookup
    preferred_language    TEXT NOT NULL DEFAULT 'or'
                          CHECK (preferred_language IN
                          ('or','hi','en','sat','kui','ho','bn','te')),
    district              TEXT NOT NULL,
    block                 TEXT,
    gram_panchayat        TEXT,
    village               TEXT,
    pincode               TEXT,
    caste_category        TEXT CHECK (caste_category IN
                          ('GEN','OBC','SC','ST','PVTG')),
    disability_status     BOOLEAN DEFAULT FALSE,
    pwd_certificate_no    TEXT,
    bpl_status            BOOLEAN DEFAULT FALSE,
    household_id          UUID,
    created_at            TIMESTAMPTZ DEFAULT now(),
    updated_at            TIMESTAMPTZ DEFAULT now(),
    source                TEXT DEFAULT 'self-registration'
);

CREATE INDEX idx_sr_phone_hash ON social_registry(phone_hash);
CREATE INDEX idx_sr_district   ON social_registry(district);
CREATE INDEX idx_sr_dob        ON social_registry(date_of_birth);

-- 1.2  Households — group of citizens sharing a household
CREATE TABLE households (
    household_id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    head_citizen_id       UUID REFERENCES social_registry(citizen_id),
    ration_card_no_enc    BYTEA,
    ration_card_type      TEXT CHECK (ration_card_type IN
                          ('AAY','PHH','SFSS','NFSA','NONE')),
    address_line1         TEXT,
    address_line2         TEXT,
    district              TEXT NOT NULL,
    block                 TEXT,
    gram_panchayat        TEXT,
    pincode               TEXT,
    monthly_income        NUMERIC(10,2),
    house_type            TEXT CHECK (house_type IN
                          ('kutcha','semi-pucca','pucca','homeless')),
    created_at            TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE social_registry
  ADD CONSTRAINT fk_sr_household
  FOREIGN KEY (household_id) REFERENCES households(household_id);

-- 1.3  Household members link table
CREATE TABLE household_members (
    household_id          UUID REFERENCES households(household_id) ON DELETE CASCADE,
    citizen_id            UUID REFERENCES social_registry(citizen_id) ON DELETE CASCADE,
    relationship_to_head  TEXT CHECK (relationship_to_head IN
                          ('self','spouse','son','daughter','father','mother',
                           'brother','sister','grandchild','other')),
    PRIMARY KEY (household_id, citizen_id)
);

-- 1.4  ID mappings — multi-ID support (Aadhaar, voter, ration, MSK)
--      Mirrors OpenG2P Verification Service pattern.
CREATE TABLE id_mappings (
    mapping_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id            UUID NOT NULL REFERENCES social_registry(citizen_id),
    id_type               TEXT NOT NULL CHECK (id_type IN
                          ('aadhaar','voter','ration','msk','pan',
                           'driving_license','mosip')),
    id_value_enc          BYTEA NOT NULL,                       -- encrypted
    id_value_hash         TEXT NOT NULL,                        -- SHA-256 for lookup
    verified              BOOLEAN DEFAULT FALSE,
    verified_at           TIMESTAMPTZ,
    verification_source   TEXT,
    created_at            TIMESTAMPTZ DEFAULT now(),
    UNIQUE (id_type, id_value_hash)
);

CREATE INDEX idx_id_mappings_citizen ON id_mappings(citizen_id);
CREATE INDEX idx_id_mappings_hash    ON id_mappings(id_value_hash);

-- 1.5  Consent records — DEPA-style, granular, revocable
CREATE TABLE consent_records (
    consent_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id            UUID NOT NULL REFERENCES social_registry(citizen_id),
    purpose               TEXT NOT NULL,                        -- e.g., 'eligibility_check.subhadra'
    data_fields           TEXT[] NOT NULL,                      -- e.g., {'phone','dob','income'}
    requester             TEXT NOT NULL,                        -- service requesting access
    granted               BOOLEAN NOT NULL,
    granted_at            TIMESTAMPTZ DEFAULT now(),
    expires_at            TIMESTAMPTZ,
    revoked_at            TIMESTAMPTZ,
    consent_artifact      JSONB                                 -- signed consent receipt
);

CREATE INDEX idx_consent_citizen ON consent_records(citizen_id);
CREATE INDEX idx_consent_purpose ON consent_records(purpose);

-- ============================================================================
-- GROUP 2: PROGRAMS & BENEFICIARIES (PBMS)
-- ============================================================================

-- 2.1  Departments (Odisha government departments)
CREATE TABLE departments (
    department_id         TEXT PRIMARY KEY,                     -- e.g., 'WCD','AGRI'
    name_en               TEXT NOT NULL,
    name_or               TEXT,                                 -- Odia
    parent_department_id  TEXT REFERENCES departments(department_id),
    contact_email         TEXT,
    helpline              TEXT,
    eabhijoga_dept_code   TEXT,                                 -- e-Abhijoga mapping
    created_at            TIMESTAMPTZ DEFAULT now()
);

-- 2.2  Programs / schemes catalogue
CREATE TABLE programs (
    program_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code                  TEXT UNIQUE NOT NULL,                 -- e.g., 'SUBHADRA','KALIA'
    name_en               TEXT NOT NULL,
    name_or               TEXT,
    department_id         TEXT REFERENCES departments(department_id),
    description_en        TEXT,
    description_or        TEXT,
    benefit_type          TEXT CHECK (benefit_type IN
                          ('cash','in-kind','service','subsidy','insurance')),
    benefit_amount        NUMERIC(12,2),
    benefit_frequency     TEXT CHECK (benefit_frequency IN
                          ('one-time','monthly','quarterly','annual','installment')),
    target_population     TEXT,                                 -- 'women 21-60 in Odisha'
    launch_date           DATE,
    status                TEXT DEFAULT 'active'
                          CHECK (status IN ('active','paused','closed')),
    portal_url            TEXT,
    grievance_url         TEXT,
    embedding             vector(1024),                         -- multilingual-e5-large
    metadata              JSONB DEFAULT '{}'::jsonb,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_programs_embedding ON programs
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 50);
CREATE INDEX idx_programs_name_trgm ON programs USING gin (name_en gin_trgm_ops);

-- 2.3  Eligibility rules (declarative, rule-engine evaluated)
CREATE TABLE eligibility_rules (
    rule_id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    program_id            UUID NOT NULL REFERENCES programs(program_id) ON DELETE CASCADE,
    rule_name             TEXT NOT NULL,
    rule_expression       JSONB NOT NULL,                       -- DSL: {">=":[{"var":"age"},21]}
    priority              INT DEFAULT 0,
    active                BOOLEAN DEFAULT TRUE,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_eligibility_program ON eligibility_rules(program_id);

-- 2.4  Beneficiary Registry — per-program enrolment (minimal PII)
CREATE TABLE beneficiary_registry (
    beneficiary_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id            UUID NOT NULL REFERENCES social_registry(citizen_id),
    program_id            UUID NOT NULL REFERENCES programs(program_id),
    enrolment_date        DATE NOT NULL DEFAULT CURRENT_DATE,
    enrolment_source      TEXT,                                 -- 'msk','self','agent','odk'
    status                TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN
                          ('pending','active','suspended','exited','rejected')),
    rejection_reason      TEXT,
    ekyc_status           TEXT CHECK (ekyc_status IN
                          ('pending','done','failed','expired')),
    ekyc_done_at          TIMESTAMPTZ,
    last_verified_at      TIMESTAMPTZ,
    metadata              JSONB DEFAULT '{}'::jsonb,
    UNIQUE (citizen_id, program_id)
);

CREATE INDEX idx_br_citizen ON beneficiary_registry(citizen_id);
CREATE INDEX idx_br_program ON beneficiary_registry(program_id);
CREATE INDEX idx_br_status  ON beneficiary_registry(status);

-- 2.5  Entitlements — what an enrolled beneficiary is entitled to
CREATE TABLE entitlements (
    entitlement_id        UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    beneficiary_id        UUID NOT NULL REFERENCES beneficiary_registry(beneficiary_id),
    installment_no        INT,
    due_date              DATE,
    amount                NUMERIC(12,2),
    status                TEXT DEFAULT 'pending'
                          CHECK (status IN ('pending','disbursed','failed','clawed-back')),
    metadata              JSONB DEFAULT '{}'::jsonb,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_entitlements_bene ON entitlements(beneficiary_id);
CREATE INDEX idx_entitlements_due  ON entitlements(due_date, status);

-- ============================================================================
-- GROUP 3: PAYMENTS (SPAR — Social Payments Account Registry)
-- ============================================================================

-- 3.1  Financial addresses — ID → bank/UPI mapping
CREATE TABLE financial_addresses (
    address_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id            UUID NOT NULL REFERENCES social_registry(citizen_id),
    address_type          TEXT NOT NULL CHECK (address_type IN
                          ('bank_account','upi','mobile_wallet')),
    account_no_enc        BYTEA,                                -- encrypted
    account_no_last4      TEXT,                                 -- for display
    ifsc                  TEXT,
    bank_name             TEXT,
    upi_id                TEXT,
    npci_mapped           BOOLEAN DEFAULT FALSE,                -- Aadhaar↔bank mapped at NPCI
    npci_mapped_at        TIMESTAMPTZ,
    is_primary            BOOLEAN DEFAULT FALSE,
    active                BOOLEAN DEFAULT TRUE,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_fa_citizen ON financial_addresses(citizen_id);

-- 3.2  Disbursements — actual payments executed
CREATE TABLE disbursements (
    disbursement_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    entitlement_id        UUID NOT NULL REFERENCES entitlements(entitlement_id),
    financial_address_id  UUID REFERENCES financial_addresses(address_id),
    amount                NUMERIC(12,2) NOT NULL,
    initiated_at          TIMESTAMPTZ DEFAULT now(),
    completed_at          TIMESTAMPTZ,
    pfms_ref              TEXT,                                 -- PFMS reference
    npci_ref              TEXT,
    status                TEXT NOT NULL DEFAULT 'initiated'
                          CHECK (status IN
                          ('initiated','processing','success',
                           'failed','reversed','on-hold')),
    failure_reason        TEXT,                                 -- 'account_dormant','aadhaar_unmapped' etc.
    retry_count           INT DEFAULT 0,
    metadata              JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_disb_entitlement ON disbursements(entitlement_id);
CREATE INDEX idx_disb_status      ON disbursements(status);

-- ============================================================================
-- GROUP 4: GRIEVANCE REDRESSAL (e-Abhijoga aligned)
-- ============================================================================

-- 4.1  Grievance categories
CREATE TABLE grievance_categories (
    category_id           TEXT PRIMARY KEY,                     -- e.g., 'PAYMENT_FAILURE'
    name_en               TEXT NOT NULL,
    name_or               TEXT,
    department_id         TEXT REFERENCES departments(department_id),
    parent_category_id    TEXT REFERENCES grievance_categories(category_id),
    description           TEXT
);

-- 4.2  SLA policies — per (department, category) — aligned with
--      Odisha Public Services Act, 2012
CREATE TABLE sla_policies (
    policy_id             UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    department_id         TEXT REFERENCES departments(department_id),
    category_id           TEXT REFERENCES grievance_categories(category_id),
    first_response_hours  INT NOT NULL DEFAULT 24,
    resolution_hours      INT NOT NULL DEFAULT 360,             -- 15 days default
    escalation_level_1_h  INT,
    escalation_level_2_h  INT,
    UNIQUE (department_id, category_id)
);

-- 4.3  Grievances (tickets)
CREATE TABLE grievances (
    grievance_id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tracking_no           TEXT UNIQUE NOT NULL,                 -- 'JM-2026-000123'
    eabhijoga_ref         TEXT,                                 -- if filed in e-Abhijoga
    citizen_id            UUID NOT NULL REFERENCES social_registry(citizen_id),
    program_id            UUID REFERENCES programs(program_id),
    department_id         TEXT NOT NULL REFERENCES departments(department_id),
    category_id           TEXT REFERENCES grievance_categories(category_id),
    title                 TEXT NOT NULL,
    description           TEXT NOT NULL,                        -- original language
    description_en        TEXT,                                 -- translated
    language              TEXT DEFAULT 'or',
    channel               TEXT NOT NULL CHECK (channel IN
                          ('voice','whatsapp','sms','web','msk','agent')),
    priority              TEXT DEFAULT 'normal'
                          CHECK (priority IN ('low','normal','high','critical')),
    status                TEXT NOT NULL DEFAULT 'open'
                          CHECK (status IN
                          ('open','acknowledged','in_progress','resolved',
                           'closed','escalated','reopened')),
    filed_at              TIMESTAMPTZ DEFAULT now(),
    sla_first_response_by TIMESTAMPTZ,
    sla_resolution_by     TIMESTAMPTZ,
    first_response_at     TIMESTAMPTZ,
    resolved_at           TIMESTAMPTZ,
    resolution_notes      TEXT,
    citizen_rating        INT CHECK (citizen_rating BETWEEN 1 AND 5),
    metadata              JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_griev_citizen    ON grievances(citizen_id);
CREATE INDEX idx_griev_status     ON grievances(status);
CREATE INDEX idx_griev_dept       ON grievances(department_id);
CREATE INDEX idx_griev_sla        ON grievances(sla_resolution_by) WHERE status NOT IN ('resolved','closed');

-- 4.4  Grievance events (state transitions, escalations, comments)
CREATE TABLE grievance_events (
    event_id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    grievance_id          UUID NOT NULL REFERENCES grievances(grievance_id) ON DELETE CASCADE,
    event_type            TEXT NOT NULL CHECK (event_type IN
                          ('filed','acknowledged','assigned','comment',
                           'status_change','escalated','resolved','reopened',
                           'sla_breached','callback_scheduled','callback_done')),
    actor_type            TEXT CHECK (actor_type IN
                          ('citizen','agent_ai','officer','system')),
    actor_id              TEXT,
    from_status           TEXT,
    to_status             TEXT,
    notes                 TEXT,
    metadata              JSONB DEFAULT '{}'::jsonb,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_grievance_events_grievance ON grievance_events(grievance_id);

-- ============================================================================
-- GROUP 5: AGENT / CONVERSATION
-- ============================================================================

-- 5.1  Conversations
CREATE TABLE conversations (
    conversation_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    citizen_id            UUID REFERENCES social_registry(citizen_id),
    channel               TEXT NOT NULL CHECK (channel IN
                          ('voice','whatsapp','sms','web')),
    language_detected     TEXT,
    started_at            TIMESTAMPTZ DEFAULT now(),
    ended_at              TIMESTAMPTZ,
    duration_seconds      INT,
    outcome               TEXT CHECK (outcome IN
                          ('resolved','grievance_filed','callback_scheduled',
                           'escalated_human','abandoned')),
    csat_rating           INT CHECK (csat_rating BETWEEN 1 AND 5),
    recording_url         TEXT,                                 -- in Cloud Storage
    total_tokens          INT,
    total_cost_inr        NUMERIC(8,4),
    metadata              JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_conv_citizen ON conversations(citizen_id);
CREATE INDEX idx_conv_started ON conversations(started_at DESC);

-- 5.2  Messages (per turn)
CREATE TABLE messages (
    message_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id       UUID NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    turn_no               INT NOT NULL,
    role                  TEXT NOT NULL CHECK (role IN
                          ('citizen','agent','system','tool')),
    content_original      TEXT,                                 -- in citizen's language
    content_en            TEXT,                                 -- English translation
    audio_url             TEXT,
    asr_confidence        NUMERIC(4,3),
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_messages_conversation ON messages(conversation_id, turn_no);

-- 5.3  Agent actions (tool calls — fully auditable)
CREATE TABLE agent_actions (
    action_id             UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    conversation_id       UUID NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    message_id            UUID REFERENCES messages(message_id),
    agent_name            TEXT NOT NULL,                        -- 'SchemeFinderAgent' etc.
    tool_name             TEXT NOT NULL,                        -- 'search_schemes'
    tool_input            JSONB NOT NULL,
    tool_output           JSONB,
    reasoning_trace       TEXT,                                 -- LLM-generated rationale
    model_used            TEXT,                                 -- 'claude-sonnet-4'
    latency_ms            INT,
    tokens_in             INT,
    tokens_out            INT,
    cost_inr              NUMERIC(8,4),
    status                TEXT CHECK (status IN ('success','error','timeout')),
    error_message         TEXT,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_actions_conversation ON agent_actions(conversation_id);
CREATE INDEX idx_actions_tool         ON agent_actions(tool_name);

-- ============================================================================
-- GROUP 6: AUDIT & OBSERVABILITY
-- ============================================================================

-- 6.1  Append-only audit log (RTI / compliance)
CREATE TABLE audit_log (
    audit_id              BIGSERIAL PRIMARY KEY,
    actor_type            TEXT NOT NULL,
    actor_id              TEXT,
    action                TEXT NOT NULL,                        -- 'read','write','consent.grant' etc.
    resource_type         TEXT NOT NULL,
    resource_id           TEXT NOT NULL,
    purpose               TEXT,
    consent_id            UUID REFERENCES consent_records(consent_id),
    ip_address            INET,
    user_agent            TEXT,
    payload               JSONB,
    created_at            TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_audit_resource ON audit_log(resource_type, resource_id);
CREATE INDEX idx_audit_created  ON audit_log(created_at DESC);

-- 6.2  Eval runs (nightly regression on hand-curated scenarios)
CREATE TABLE eval_runs (
    run_id                UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    run_at                TIMESTAMPTZ DEFAULT now(),
    git_sha               TEXT,
    model_version         TEXT,
    prompt_version        TEXT,
    scenario_count        INT,
    passed                INT,
    failed                INT,
    avg_latency_ms        INT,
    total_cost_inr        NUMERIC(10,2),
    faithfulness          NUMERIC(4,3),                         -- RAGAS metric
    answer_relevance      NUMERIC(4,3),
    tool_success_rate     NUMERIC(4,3),
    report                JSONB
);

-- ============================================================================
-- SEED DATA — Odisha pilot
-- ============================================================================

-- Departments
INSERT INTO departments (department_id, name_en, name_or, helpline, eabhijoga_dept_code) VALUES
  ('WCD',    'Women & Child Development',       'ମହିଳା ଓ ଶିଶୁ ବିକାଶ ବିଭାଗ',          '181',         'WCD'),
  ('AGRI',   'Agriculture & Farmers Empowerment','କୃଷି ଓ କୃଷକ ସଶକ୍ତିକରଣ ବିଭାଗ',       '155333',      'AGRI'),
  ('HEALTH', 'Health & Family Welfare',          'ସ୍ୱାସ୍ଥ୍ୟ ଓ ପରିବାର କଲ୍ୟାଣ ବିଭାଗ',      '104',         'HFW'),
  ('FCS',    'Food Supplies & Consumer Welfare', 'ଖାଦ୍ୟ ଯୋଗାଣ ଓ ଉପଭୋକ୍ତା କଲ୍ୟାଣ',     '1967',        'FSCW'),
  ('SME',    'School & Mass Education',          'ବିଦ୍ୟାଳୟ ଓ ଗଣଶିକ୍ଷା ବିଭାଗ',          '155335',      'SME'),
  ('ST_SC',  'ST & SC Development',              'ଅନୁସୂଚିତ ଜାତି ଓ ଜନଜାତି ବିକାଶ',       '1800-345-6724','SSD'),
  ('REV',    'Revenue & Disaster Management',    'ରାଜସ୍ୱ ଓ ବିପର୍ଯ୍ୟୟ ପରିଚାଳନା',        '1070',        'RDM'),
  ('GA',     'General Administration',           'ସାଧାରଣ ପ୍ରଶାସନ',                  '1800-345-6770','GA');

-- Programs (flagship Odisha schemes)
INSERT INTO programs (code, name_en, name_or, department_id, benefit_type, benefit_amount, benefit_frequency, target_population, launch_date, portal_url) VALUES
  ('SUBHADRA', 'Subhadra Yojana',              'ସୁଭଦ୍ରା ଯୋଜନା',              'WCD',    'cash',    50000, 'installment', 'Women aged 21-60 in Odisha, income < 2.5L', '2024-09-17', 'https://subhadra.odisha.gov.in'),
  ('KALIA',    'KALIA Scheme',                 'କାଳିଆ ଯୋଜନା',                'AGRI',   'cash',    10000, 'annual',      'Small & marginal farmers in Odisha',         '2018-12-21', 'https://kalia.odisha.gov.in'),
  ('BSKY',     'Biju Swasthya Kalyana Yojana', 'ବିଜୁ ସ୍ୱାସ୍ଥ୍ୟ କଲ୍ୟାଣ ଯୋଜନା',     'HEALTH', 'service', 500000,'annual',      'All Odisha residents (cashless health cover)', '2018-08-15', 'https://bsky.odisha.gov.in'),
  ('KHUSHI',   'Khushi Scheme',                'ଖୁସି ଯୋଜନା',                 'SME',    'in-kind', NULL,  'monthly',     'Girl students Class 6-12 in govt schools',    '2018-02-26', NULL),
  ('AKANKSHYA','Akankshya Yojana',             'ଆକାଙ୍କ୍ଷା ଯୋଜନା',             'ST_SC',  'service', NULL,  'annual',      'SC/ST students pursuing higher education',    '2015-01-01', NULL),
  ('OSFSS',    'Odisha State Food Security',   'ଓଡ଼ିଶା ରାଜ୍ୟ ଖାଦ୍ୟ ସୁରକ୍ଷା',      'FCS',    'in-kind', NULL,  'monthly',     'Families excluded from NFSA',                 '2018-10-01', NULL);

-- Eligibility rules (sample for Subhadra)
INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
SELECT program_id, 'age_range', '{"and":[{">=":[{"var":"age"},21]},{"<=":[{"var":"age"},60]}]}'::jsonb, 1
FROM programs WHERE code = 'SUBHADRA';

INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
SELECT program_id, 'gender_female', '{"==":[{"var":"gender"},"F"]}'::jsonb, 2
FROM programs WHERE code = 'SUBHADRA';

INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
SELECT program_id, 'income_cap', '{"<":[{"var":"household_income"},250000]}'::jsonb, 3
FROM programs WHERE code = 'SUBHADRA';

INSERT INTO eligibility_rules (program_id, rule_name, rule_expression, priority)
SELECT program_id, 'odisha_resident', '{"==":[{"var":"state"},"Odisha"]}'::jsonb, 4
FROM programs WHERE code = 'SUBHADRA';

-- Grievance categories (e-Abhijoga aligned)
INSERT INTO grievance_categories (category_id, name_en, name_or, department_id) VALUES
  ('PAYMENT_FAILURE',     'Payment / disbursement failure',  'ପଇଠ ବିଫଳ',              NULL),
  ('EKYC_PENDING',        'E-KYC pending / failed',           'ଇ-କେୱାଇସି ବାକି',          NULL),
  ('ELIGIBILITY_REJECT',  'Wrongly rejected for eligibility', 'ଯୋଗ୍ୟତା ଭୁଲ ଭାବେ ଅସ୍ୱୀକୃତ', NULL),
  ('DOC_MISSING',         'Document missing / mismatch',      'ଦଲିଲ ଅନୁପସ୍ଥିତ',           NULL),
  ('RATION_NOT_RECEIVED', 'Ration not received',              'ରାସନ ମିଳିନାହିଁ',           'FCS'),
  ('SCHEME_INFO',         'Need scheme information',          'ଯୋଜନା ତଥ୍ୟ ଦରକାର',         NULL),
  ('STATUS_INQUIRY',      'Application / payment status',     'ସ୍ଥିତି ଅନୁସନ୍ଧାନ',          NULL),
  ('CORRUPTION',          'Corruption / bribery report',      'ଭ୍ରଷ୍ଟାଚାର ରିପୋର୍ଟ',       'GA');

-- SLA policies (per Odisha Public Services Act, 2012)
INSERT INTO sla_policies (department_id, category_id, first_response_hours, resolution_hours, escalation_level_1_h, escalation_level_2_h) VALUES
  ('WCD',   'PAYMENT_FAILURE',  24,  336, 168, 240),  -- 14 days resolution
  ('WCD',   'EKYC_PENDING',     24,  168,  72, 120),  -- 7 days
  ('AGRI',  'PAYMENT_FAILURE',  24,  336, 168, 240),
  ('FCS',   'RATION_NOT_RECEIVED', 12, 168,  48,  96),
  ('HEALTH','STATUS_INQUIRY',    6,   72,  24,  48),
  ('GA',    'CORRUPTION',       24,  720, 240, 480);  -- 30 days

-- Pilot districts only (rest of state added later)
COMMENT ON TABLE social_registry IS
  'Pilot districts seeded: Mayurbhanj (tribal, Santali), Koraput (tribal, Kui), Khordha (urban, Odia/English)';

-- ============================================================================
-- HELPER VIEWS
-- ============================================================================

-- Active SLA breaches (powers the EscalationAgent)
CREATE OR REPLACE VIEW v_sla_breaches AS
SELECT g.grievance_id,
       g.tracking_no,
       g.citizen_id,
       g.department_id,
       g.status,
       g.sla_resolution_by,
       EXTRACT(EPOCH FROM (now() - g.sla_resolution_by))/3600 AS hours_overdue
FROM   grievances g
WHERE  g.status NOT IN ('resolved','closed')
  AND  g.sla_resolution_by < now();

-- Pending disbursements with failure reasons (powers diagnostic agent)
CREATE OR REPLACE VIEW v_pending_payments AS
SELECT b.citizen_id,
       p.code           AS scheme,
       e.entitlement_id,
       e.due_date,
       e.amount,
       d.status         AS disbursement_status,
       d.failure_reason
FROM   entitlements e
JOIN   beneficiary_registry b ON e.beneficiary_id = b.beneficiary_id
JOIN   programs p             ON b.program_id     = p.program_id
LEFT   JOIN disbursements d   ON d.entitlement_id = e.entitlement_id
WHERE  e.status IN ('pending','failed');

-- ============================================================================
-- END OF SCHEMA
-- ============================================================================
"""


# ---------------------------------------------------------------------------
# Statement splitter.
# ---------------------------------------------------------------------------

# Matches an opening dollar-quote tag, e.g. ``$$`` or ``$tag$``.
_DOLLAR_TAG_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")


def _split_sql(sql: str) -> list[str]:
    """Split a Postgres SQL script into individual statements.

    Honors:
      * line comments (``--`` to end of line) — kept in the output
      * block comments (``/* ... */``)        — kept in the output
      * single-quoted strings, with ``''`` escapes
      * dollar-quoted strings (``$tag$ ... $tag$``)

    Returns a list of trimmed, non-empty statements with no trailing
    semicolons.
    """

    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        c = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        # Line comment: consume up to and including newline.
        if c == "-" and nxt == "-":
            j = sql.find("\n", i)
            if j == -1:
                buf.append(sql[i:])
                i = n
            else:
                buf.append(sql[i : j + 1])
                i = j + 1
            continue

        # Block comment.
        if c == "/" and nxt == "*":
            j = sql.find("*/", i + 2)
            if j == -1:
                # Unterminated — append rest and stop.
                buf.append(sql[i:])
                i = n
            else:
                buf.append(sql[i : j + 2])
                i = j + 2
            continue

        # Single-quoted string. Postgres uses '' to escape a literal quote.
        if c == "'":
            buf.append(c)
            i += 1
            while i < n:
                ch = sql[i]
                if ch == "'":
                    # Look for doubled '' (escaped quote).
                    if i + 1 < n and sql[i + 1] == "'":
                        buf.append("''")
                        i += 2
                        continue
                    buf.append(ch)
                    i += 1
                    break
                buf.append(ch)
                i += 1
            continue

        # Dollar-quoted string.
        if c == "$":
            m = _DOLLAR_TAG_RE.match(sql, i)
            if m is not None:
                tag = m.group(0)  # full ``$...$`` token
                buf.append(tag)
                i = m.end()
                end = sql.find(tag, i)
                if end == -1:
                    # Unterminated — append rest and stop.
                    buf.append(sql[i:])
                    i = n
                else:
                    buf.append(sql[i:end])
                    buf.append(tag)
                    i = end + len(tag)
                continue

        # Statement terminator.
        if c == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue

        buf.append(c)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)

    return statements


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in _split_sql(SCHEMA_SQL):
        bind.execute(text(stmt))


def downgrade() -> None:
    # The schema has a circular FK between social_registry and households:
    #   social_registry.household_id  -> households(household_id)   (fk_sr_household)
    #   households.head_citizen_id    -> social_registry(citizen_id) (auto-named)
    # Drop the named constraint first so the two tables can be torn down
    # independently. Views are dropped before the tables they read from.
    statements = [
        "DROP VIEW IF EXISTS v_pending_payments",
        "DROP VIEW IF EXISTS v_sla_breaches",
        "ALTER TABLE social_registry DROP CONSTRAINT IF EXISTS fk_sr_household",
        # Reverse dependency order.
        "DROP TABLE IF EXISTS eval_runs",
        "DROP TABLE IF EXISTS audit_log",
        "DROP TABLE IF EXISTS agent_actions",
        "DROP TABLE IF EXISTS messages",
        "DROP TABLE IF EXISTS conversations",
        "DROP TABLE IF EXISTS grievance_events",
        "DROP TABLE IF EXISTS grievances",
        "DROP TABLE IF EXISTS sla_policies",
        "DROP TABLE IF EXISTS grievance_categories",
        "DROP TABLE IF EXISTS disbursements",
        "DROP TABLE IF EXISTS financial_addresses",
        "DROP TABLE IF EXISTS entitlements",
        "DROP TABLE IF EXISTS beneficiary_registry",
        "DROP TABLE IF EXISTS eligibility_rules",
        "DROP TABLE IF EXISTS programs",
        "DROP TABLE IF EXISTS departments",
        "DROP TABLE IF EXISTS consent_records",
        "DROP TABLE IF EXISTS id_mappings",
        "DROP TABLE IF EXISTS household_members",
        "DROP TABLE IF EXISTS social_registry",
        "DROP TABLE IF EXISTS households",
        # Extensions are intentionally left installed — they may be shared
        # by other databases/migrations and dropping them is rarely what
        # you want in a downgrade.
    ]
    bind = op.get_bind()
    for stmt in statements:
        bind.execute(text(stmt))
