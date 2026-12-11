-- Owner reviewed provisioning only. New isolated schema/role; no startup DDL.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_rre_commitment_writer') THEN RAISE EXCEPTION 'review existing role'; END IF;
END $$;
CREATE ROLE nova_rre_commitment_writer NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE SCHEMA nova_rre_commitment_v1;
REVOKE ALL ON SCHEMA nova_rre_commitment_v1 FROM PUBLIC;
CREATE TABLE nova_rre_commitment_v1.receipt(
 decision_day date PRIMARY KEY CHECK(decision_day>=DATE '2026-12-14'),
 entry_day date NOT NULL UNIQUE CHECK(entry_day>decision_day),
 run_id bigint NOT NULL UNIQUE CHECK(run_id>0),
 artifact_id bigint NOT NULL UNIQUE CHECK(artifact_id>0),
 artifact_created_at timestamptz NOT NULL,
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 body bytea NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8192),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(encode(sha256(body),'hex')=digest),
 CHECK((artifact_created_at AT TIME ZONE 'Asia/Seoul')::date=entry_day),
 CHECK((artifact_created_at AT TIME ZONE 'Asia/Seoul')::time>=TIME '08:00' AND (artifact_created_at AT TIME ZONE 'Asia/Seoul')::time<TIME '08:55')
);
CREATE FUNCTION nova_rre_commitment_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576476);
 IF (SELECT count(*) FROM nova_rre_commitment_v1.receipt)>=60 THEN RAISE EXCEPTION 'receipt cap'; END IF;
 IF NEW.artifact_created_at>clock_timestamp() THEN RAISE EXCEPTION 'future artifact'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER receipt_admission BEFORE INSERT ON nova_rre_commitment_v1.receipt FOR EACH ROW EXECUTE FUNCTION nova_rre_commitment_v1.admit();
REVOKE ALL ON FUNCTION nova_rre_commitment_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_rre_commitment_v1.receipt FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_rre_commitment_v1 TO nova_rre_commitment_writer;
GRANT SELECT ON nova_rre_commitment_v1.receipt TO nova_rre_commitment_writer;
GRANT INSERT(decision_day,entry_day,run_id,artifact_id,artifact_created_at,digest,body) ON nova_rre_commitment_v1.receipt TO nova_rre_commitment_writer;
COMMIT;
