-- Research only. DBA executes in a separate research database after review.
-- Existing nova_forward_research (60-session sizing protocol) is unchanged.
BEGIN;
CREATE SCHEMA IF NOT EXISTS nova_volume_forward;
CREATE TABLE IF NOT EXISTS nova_volume_forward.receipts (
  protocol text NOT NULL CHECK (protocol = 'NOVA-VOLUME-PERSISTENCE-FORWARD-20261129-01'),
  seq integer NOT NULL CHECK (seq BETWEEN -1 AND 249),
  signal_day date,
  previous text CHECK (previous ~ '^[0-9a-f]{64}$'),
  receipt text NOT NULL CHECK (receipt ~ '^[0-9a-f]{64}$'),
  payload text NOT NULL CHECK (length(payload) BETWEEN 2 AND 10000000),
  received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (protocol, seq),
  UNIQUE (protocol, receipt),
  UNIQUE (protocol, signal_day),
  CHECK ((seq=-1 AND previous IS NULL AND signal_day IS NULL)
      OR (seq>=0 AND previous IS NOT NULL AND signal_day IS NOT NULL))
);
CREATE OR REPLACE FUNCTION nova_volume_forward.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'append only volume receipts'; END $$;
CREATE OR REPLACE FUNCTION nova_volume_forward.verify_append() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE prior_hash text; prior_day date;
BEGIN
  NEW.received_at := clock_timestamp();
  IF NEW.seq >= 0 THEN
    SELECT receipt, signal_day INTO prior_hash, prior_day
    FROM nova_volume_forward.receipts WHERE protocol=NEW.protocol AND seq=NEW.seq-1;
    IF NOT FOUND OR prior_hash IS DISTINCT FROM NEW.previous THEN
      RAISE EXCEPTION 'missing or mismatched predecessor';
    END IF;
    IF prior_day IS NOT NULL AND NEW.signal_day <= prior_day THEN
      RAISE EXCEPTION 'nonchronological signal date';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS volume_verify_append ON nova_volume_forward.receipts;
CREATE TRIGGER volume_verify_append BEFORE INSERT ON nova_volume_forward.receipts
FOR EACH ROW EXECUTE FUNCTION nova_volume_forward.verify_append();
DROP TRIGGER IF EXISTS volume_no_mutation ON nova_volume_forward.receipts;
CREATE TRIGGER volume_no_mutation BEFORE UPDATE OR DELETE ON nova_volume_forward.receipts
FOR EACH ROW EXECUTE FUNCTION nova_volume_forward.reject_mutation();
DROP TRIGGER IF EXISTS volume_no_truncate ON nova_volume_forward.receipts;
CREATE TRIGGER volume_no_truncate BEFORE TRUNCATE ON nova_volume_forward.receipts
FOR EACH STATEMENT EXECUTE FUNCTION nova_volume_forward.reject_mutation();
REVOKE ALL ON SCHEMA nova_volume_forward FROM PUBLIC;
REVOKE ALL ON nova_volume_forward.receipts FROM PUBLIC;
COMMIT;
-- Grant only schema USAGE, table SELECT and column INSERT excluding received_at
-- to a dedicated NONOWNER, NONSUPERUSER writer; no UPDATE/DELETE/TRUNCATE/DDL.
-- The owner can still rewrite the table. External receipt anchoring, canonical
-- payload hash verification, official calendar, timestamp deadline validation,
-- and controlled activation are separate mandatory prerequisites.
-- This DDL is not applied automatically, and never enables orders.
