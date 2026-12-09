-- Provision only in a dedicated paper database with a separately created role.
-- No production execution or shared-table privileges in this migration.
CREATE SCHEMA nova_paper_v1;
REVOKE ALL ON SCHEMA nova_paper_v1 FROM PUBLIC;
CREATE TABLE nova_paper_v1.account (
 account_id uuid PRIMARY KEY,
 config jsonb NOT NULL CHECK (jsonb_typeof(config)='object'),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE nova_paper_v1.event (
 account_id uuid NOT NULL REFERENCES nova_paper_v1.account(account_id),
 seq integer NOT NULL CHECK(seq BETWEEN 1 AND 2000),
 event_id uuid NOT NULL,
 body jsonb NOT NULL CHECK(jsonb_typeof(body)='object'),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(account_id,seq), UNIQUE(account_id,event_id)
);
REVOKE ALL ON ALL TABLES IN SCHEMA nova_paper_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_paper_v1 TO nova_paper_writer;
GRANT SELECT ON nova_paper_v1.account,nova_paper_v1.event TO nova_paper_writer;
GRANT INSERT(account_id,config) ON nova_paper_v1.account TO nova_paper_writer;
GRANT INSERT(account_id,seq,event_id,body) ON nova_paper_v1.event TO nova_paper_writer;
