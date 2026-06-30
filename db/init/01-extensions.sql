-- JanMitra — Postgres extensions bootstrap.
-- Runs once, on first boot of the postgres container (empty data dir).
-- The pgvector/pgvector:pg15 image already includes these, but we re-declare
-- them defensively so a swap to a vanilla postgres:15 image would still
-- fail loudly on a missing extension rather than silently at query time.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS vector;
