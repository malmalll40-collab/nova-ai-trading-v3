-- DBA review and execute on a research database only. No automatic deployment.
-- Use a distinct non-owner writer role; grant only SELECT, INSERT on this table.
CREATE SCHEMA IF NOT EXISTS nova_forward_research;
CREATE TABLE IF NOT EXISTS nova_forward_research.receipts (
  protocol text NOT NULL,
  seq integer NOT NULL CHECK(seq BETWEEN -1 AND 59),
  previous text CHECK(previous ~ '^[0-9a-f]{64}$'),
  receipt text NOT NULL CHECK(receipt ~ '^[0-9a-f]{64}$'),
  payload text NOT NULL,
  received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(protocol,seq), UNIQUE(protocol,receipt),
  CHECK((seq=-1 AND previous IS NULL) OR (seq>=0 AND previous IS NOT NULL))
);
CREATE OR REPLACE FUNCTION nova_forward_research.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'append only research receipts'; END $$;
DROP TRIGGER IF EXISTS receipts_no_mutation ON nova_forward_research.receipts;
CREATE TRIGGER receipts_no_mutation BEFORE UPDATE OR DELETE ON nova_forward_research.receipts
FOR EACH ROW EXECUTE FUNCTION nova_forward_research.reject_mutation();
DROP TRIGGER IF EXISTS receipts_no_truncate ON nova_forward_research.receipts;
CREATE TRIGGER receipts_no_truncate BEFORE TRUNCATE ON nova_forward_research.receipts
FOR EACH STATEMENT EXECUTE FUNCTION nova_forward_research.reject_mutation();
REVOKE ALL ON SCHEMA nova_forward_research FROM PUBLIC;
REVOKE ALL ON nova_forward_research.receipts FROM PUBLIC;
-- DBA: GRANT USAGE ON SCHEMA nova_forward_research TO <dedicated_writer>;
-- DBA: GRANT SELECT ON nova_forward_research.receipts TO <dedicated_writer>;
-- DBA: GRANT INSERT (protocol,seq,previous,receipt,payload) ON nova_forward_research.receipts TO <dedicated_writer>;
-- Do not grant INSERT on received_at: server supplies clock_timestamp().
-- The table owner can still rewrite or remove it; a separate trust domain is required.
