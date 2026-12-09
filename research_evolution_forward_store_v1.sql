-- Owner-reviewed provisioning only, never executed by the research runner.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_evolution_writer' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_evolution_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_evolution_forward_v1;
REVOKE ALL ON SCHEMA nova_evolution_forward_v1 FROM PUBLIC;
CREATE TABLE nova_evolution_forward_v1.evidence(
 entry_day date PRIMARY KEY CHECK(entry_day>=DATE '2026-12-11'),
 prepared_at timestamptz NOT NULL,
 entry_open timestamptz NOT NULL,
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 packed bytea NOT NULL CHECK(octet_length(packed) BETWEEN 1 AND 2097152),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(entry_day=(entry_open AT TIME ZONE 'Asia/Seoul')::date),
 CHECK(entry_day=(prepared_at AT TIME ZONE 'Asia/Seoul')::date),
 CHECK(prepared_at<=stored_at AND stored_at<entry_open AND stored_at-prepared_at<=interval '120 seconds')
);
CREATE FUNCTION nova_evolution_forward_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576249);
 IF (SELECT count(*) FROM nova_evolution_forward_v1.evidence)>=60 THEN RAISE EXCEPTION 'Evolution evidence cap'; END IF;
 IF pg_database_size(current_database())+octet_length(NEW.packed)+16777216>367001600 THEN RAISE EXCEPTION 'Evolution storage guard'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER evidence_admission BEFORE INSERT ON nova_evolution_forward_v1.evidence FOR EACH ROW EXECUTE FUNCTION nova_evolution_forward_v1.admit();
REVOKE ALL ON FUNCTION nova_evolution_forward_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_evolution_forward_v1.evidence FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_evolution_forward_v1 TO nova_evolution_writer;
GRANT SELECT ON nova_evolution_forward_v1.evidence TO nova_evolution_writer;
GRANT INSERT(entry_day,prepared_at,entry_open,digest,packed) ON nova_evolution_forward_v1.evidence TO nova_evolution_writer;
COMMIT;
