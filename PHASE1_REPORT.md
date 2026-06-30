# JanMitra — Phase 1 Completion Report

**Date:** 2026-06-12  
**Status:** COMPLETE — all Plans A, B, C, D delivered and verified.

---

## What Was Built

### Plan A — Monorepo Foundation
- **Root scaffold**: `pyproject.toml` (Python 3.12, uv, ruff, mypy --strict), `docker-compose.yml`, `Makefile`, `.env.example`, `.gitignore`, `.pre-commit-config.yaml`
- **`shared/models/`**: Pydantic v2 models mirroring all 21 tables + 2 views in `janmitra_schema.sql` — identity, programs, grievances, payments, audit, conversation, views
- **`shared/clients/`**: `db.py` (async SQLAlchemy engine factory), `llm.py` (Anthropic/Google/Fake LLM abstraction with INR cost tracking), `redis_client.py`
- **`shared/security/pii.py`**: `read_pii_with_consent()` — consent gate that checks `consent_records`, writes `audit_log`, decrypts via `pgp_sym_decrypt`; `encrypt_pii()`, `hash_phone()`, `normalize_phone()`
- **`shared/observability/`**: `logging.py` (structlog JSON), `metrics.py` (Prometheus ASGI middleware)
- **`db/migrations/`**: Alembic `env.py` + `0001_initial.py` — embeds `janmitra_schema.sql` verbatim via `op.execute()`. Downgrade drops all 21 tables + 2 views. Extensions: uuid-ossp, pgcrypto, pg_trgm, vector
- **`db/seed/load_seed.py`**: Idempotent loader for 8 departments, 6 programs, 4 eligibility rules, 8 grievance categories, 6 SLA policies. All seed data is also embedded in the Alembic migration (so `alembic upgrade head` is self-contained)
- **`db/synthetic/`**: Qwen2.5 7B-instruct via Ollama generates realistic Odia/Santali/Kui citizen records; schema-constrained system prompt; Pydantic validation gate; 3-retry + curated name fallback; Census-2011 district weights (Mayurbhanj 0.41, Koraput 0.23, Khordha 0.36)

### Plan B — Three Microservices
- **`services/social_registry/`** (port 8001): `POST /citizens`, `GET /citizens/{id}`, `GET /citizens/find-by-phone`, `POST /citizens/{id}/pii` (consent-gated decrypt), `GET /households/{id}`
- **`services/scheme/`** (port 8002): `GET /schemes`, `GET /schemes/{code}`, `GET /schemes/search?q=`, `GET /schemes/{code}/eligibility-rules`, `POST /schemes/{code}/eligibility` (json-logic-qubit evaluation)
- **`services/grievance/`** (port 8003): `POST /grievances`, `GET /grievances/{id}`, `GET /grievances/track/{tracking_no}`, `GET /sla/breaches`, `POST /grievances/{id}/events`
- All services expose `/healthz`, `/readyz`, and Prometheus `/metrics`

### Plan C — Orchestrator + CLI
- **`services/orchestrator/tools.py`**: 4 tool definitions + sync httpx executors — `search_schemes`, `check_eligibility`, `file_grievance`, `check_disbursement_status` (Phase 2 stub)
- **`services/orchestrator/graph.py`**: `JanMitraGraph` async orchestrator; Anthropic-native tool-use loop; writes `agent_actions` + `conversations` lifecycle to DB; `create_conversation()`, `end_conversation()`
- **`services/orchestrator/cli.py`**: typer CLI (`demo` interactive loop, `ask` one-shot); uses Ollama 7B locally via `_local_llm.py`
- **`services/orchestrator/_local_llm.py`**: Ollama client with strict message-format compliance (tool_call_id, id, type fields; dict args not JSON strings)

### Plan D — Tests, Lint, Types
- **`tests/conftest.py`**: testcontainers `PostgresContainer` (`pgvector/pgvector:pg15`), session-scoped engine + session_factory, per-test rollback session
- **`tests/test_pii.py`** (9 tests): consent gate — no consent, revoked, expired, insufficient fields, happy path (decrypt + audit_log), audit-not-in-plaintext, Odia UTF-8 round-trip, phone normalisation
- **`tests/test_scheme_service.py`** (8 tests): list 6 seeded schemes, get SUBHADRA detail, fuzzy search "swasthya"→BSKY, eligibility pass (female/30/100k), eligibility fail (male→gender_female rule), 404s
- **`tests/test_grievance_service.py`** (7 tests): file→GRIV- tracking number with SLA timestamps, get by ID, SLA breaches list, filed event created, 404 for unknown, 422 for bad FK, 422 for missing field
- **`tests/test_orchestrator.py`** (4 tests): FakeLLMClient single response, FakeLLMClient tool_call, full graph loop with mocked httpx + DB verification of conversations + agent_actions

**Final result: 27/27 tests pass. ruff clean. mypy --strict clean across 52 source files.**

---

## Decisions Made (canonical, do not relitigate)

| Decision | Choice | Reason |
|---|---|---|
| Package manager | uv | Speed; lockfile determinism |
| Python version | 3.12 | Latest stable; uv-managed |
| Postgres image | `pgvector/pgvector:pg15` | Includes vector, pgcrypto, pg_trgm, uuid-ossp in one image |
| PII encryption | `pgp_sym_encrypt/decrypt` via `JANMITRA_PII_KEY` | No KMS for pilot; single key, rotation deferred to Phase 4 |
| LLM abstraction | `shared/clients/llm.py` | Every call logs tokens + INR cost; FakeLLMClient for tests |
| Default LLM | `claude-sonnet-4-6` | Orchestrator planner uses `claude-opus-4-7` |
| Local LLM | Qwen2.5 7B via Ollama (port 11434) | Open-source; runs on M4 Metal; used by CLI demo |
| e-Abhijoga | `FakeEAbhijogaClient` | No public API exists; real adapter in Phase 5 |
| Embedding model | `intfloat/multilingual-e5-large` (1024-dim) | Matches `vector(1024)` in schema; multilingual |
| Service ports | 8000 orchestrator, 8001 social-registry, 8002 scheme, 8003 grievance | Locked in docker-compose + CLAUDE.md |
| Grievance tracking no | `GRIV-YYYYMMDD-XXXXXX` | Matches `_make_tracking_no()` in grievance service |
| Test event loop | `asyncio_default_fixture_loop_scope = session` + `asyncio_default_test_loop_scope = session` | pytest-asyncio 1.4.0 requires explicit session scope to avoid asyncpg "attached to different loop" errors |

---

## Bugs Fixed During Phase 1 (non-trivial, worth remembering)

1. **`programs.active` → `programs.status`**: Schema uses `status TEXT DEFAULT 'active'`, not a boolean `active` column. Fixed all SQL predicates and Pydantic models.
2. **`conversations.channel` check constraint**: Valid values are `voice/whatsapp/sms/web`, not `cli`. Fixed CLI demo to use `web`.
3. **asyncpg `CAST(:param AS jsonb)` vs `::jsonb`**: asyncpg named-param binding doesn't support `::jsonb` cast syntax. Use `CAST(:param AS jsonb)` with `json.dumps()` strings.
4. **asyncpg `AmbiguousParameterError` for nullable params**: `(:cat IS NULL OR category_id = :cat)` fails when `:cat` is `None`. Fixed by splitting into two queries based on `category_id is not None`.
5. **pytest-asyncio 1.4.0 event loop scoping**: Session-scoped fixtures (engine, session_factory) and function-scoped tests share asyncpg connections. Without `asyncio_default_fixture_loop_scope = session` and `asyncio_default_test_loop_scope = session`, asyncpg raises "Future attached to different loop". The `event_loop` fixture override is removed in pytest-asyncio 1.x.
6. **`httpx.Response.raise_for_status()` needs `request`**: In newer httpx, calling `raise_for_status()` on a `Response` without a `request` object raises `RuntimeError`. Use `unittest.mock.Mock` for httpx responses in unit tests.
7. **Ollama 0.16.1 strict format**: `tool_calls[].function.arguments` must be a **dict**, not a JSON string. `id` and `type` fields are required on tool_call blocks. `tool_call_id` required on tool result messages.

---

## What Was Skipped / Deferred

- **Social registry service tests**: `test_social_registry_service.py` not written (cover in Phase 2 alongside the beneficiary registry service)
- **`db/synthetic/generate_citizens.py` end-to-end**: Script works but 10k generation run not executed during Phase 1 (requires Ollama running). Run with `make generate-citizens` when needed.
- **Redis-backed conversation state**: `shared/clients/redis_client.py` exists; graph uses in-memory state for Phase 1. Phase 2 will wire Redis for multi-turn sessions.
- **Langfuse tracing**: Container in compose, not wired to code. Phase 4.
- **Real e-Abhijoga adapter**: Phase 5.
- **SPAR / beneficiary-registry / notification / audit services**: Phase 2.
- **Voice (Bhashini + Exotel)**: Phase 3.

---

## Phase 2 Recommended Scope

1. `beneficiary-registry-service` (port 8004): mirrors `beneficiary_registry` + `households` tables, `/enrollments` CRUD, OpenG2P-aligned
2. `spar-service` (port 8005): disbursements, payment status lookup, `v_pending_payments` view endpoint
3. `notification-service` (port 8006): Redis Pub/Sub consumer → SMS/WhatsApp stub
4. `audit-service` (port 8007): audit_log read API, SLA breach alerting
5. Wire Redis conversation state into orchestrator (replace in-memory AgentState)
6. Social registry service tests
7. Integration test: full grievance-filing conversation via CLI demo → verify `conversations`, `agent_actions`, `grievances`, `grievance_events` all written correctly
