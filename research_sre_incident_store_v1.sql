-- Reviewed owner provisioning only. No startup DDL, no shared production role changes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_sre_writer' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_sre_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_sre_incident_v1;
REVOKE ALL ON SCHEMA nova_sre_incident_v1 FROM PUBLIC;
CREATE TABLE nova_sre_incident_v1.evidence(
 case_id text PRIMARY KEY CHECK(case_id ~ '^[A-Z0-9_]{1,80}$'),
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 body bytea NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8192),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(encode(sha256(body),'hex')=digest)
);
CREATE FUNCTION nova_sre_incident_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576251);
 IF (SELECT count(*) FROM nova_sre_incident_v1.evidence)>=500 THEN RAISE EXCEPTION 'SRE evidence cap'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER evidence_admission BEFORE INSERT ON nova_sre_incident_v1.evidence FOR EACH ROW EXECUTE FUNCTION nova_sre_incident_v1.admit();
REVOKE ALL ON FUNCTION nova_sre_incident_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_sre_incident_v1.evidence FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_sre_incident_v1 TO nova_sre_writer;
GRANT SELECT ON nova_sre_incident_v1.evidence TO nova_sre_writer;
GRANT INSERT(case_id,digest,body) ON nova_sre_incident_v1.evidence TO nova_sre_writer;
COMMIT;
