-- JanMitra — database-level documentation.
-- The PII encryption key is NOT stored in the database — it is supplied by
-- the application layer (env var JANMITRA_PII_KEY) and passed as the second
-- argument to pgp_sym_encrypt / pgp_sym_decrypt on every call. This file
-- exists only to attach a discoverable comment to the database.

COMMENT ON DATABASE janmitra IS
  'JanMitra OpenG2P-aligned voice-first grievance platform — see janmitra_schema.sql';
