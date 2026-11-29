-- Execute only in nova_research; existing historical snapshot tables required.
-- No production database changes; DBA supplies a distinct restricted writer.
BEGIN;
DO $$ BEGIN
  IF current_database() <> 'nova_research' THEN
    RAISE EXCEPTION 'wrong database';
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS nova_volume_stage.collection_attempt (
  day date PRIMARY KEY,
  claimed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON nova_volume_stage.collection_attempt FROM PUBLIC;
COMMIT;
-- Grant writer USAGE on schema, SELECT on four staging tables,
-- INSERT on snapshot(day,digest), stock(day,code,market,payload),
-- market_index(day,market,payload), collection_attempt(day).
-- Do not grant UPDATE, DELETE, TRUNCATE, DDL or timestamp INSERT.
-- Review role inheritance and owner separately.
