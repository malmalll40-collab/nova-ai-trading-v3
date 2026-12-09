-- Explicit owner-reviewed provisioning only; not a runtime migration.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_paper_depth_writer' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_paper_depth_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_paper_depth_v1;
REVOKE ALL ON SCHEMA nova_paper_depth_v1 FROM PUBLIC;
CREATE TABLE nova_paper_depth_v1.entry_evidence(
 entry_day date PRIMARY KEY CHECK(entry_day>=DATE '2026-12-11'),
 entry_open timestamptz NOT NULL,
 observed_at timestamptz NOT NULL,
 batch_digest text NOT NULL CHECK(batch_digest ~ '^[0-9a-f]{64}$'),
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 packed bytea NOT NULL CHECK(octet_length(packed) BETWEEN 1 AND 262144),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(entry_day=(entry_open AT TIME ZONE 'Asia/Seoul')::date),
 CHECK(entry_open<=observed_at AND observed_at<=stored_at
       AND stored_at<=entry_open+interval '60 seconds'
       AND stored_at-observed_at<=interval '10 seconds')
);
CREATE FUNCTION nova_paper_depth_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576249);
 IF (SELECT count(*) FROM nova_paper_depth_v1.entry_evidence)>=60 THEN RAISE EXCEPTION 'depth evidence cap'; END IF;
 IF pg_database_size(current_database())+octet_length(NEW.packed)+16777216>367001600 THEN RAISE EXCEPTION 'depth storage guard'; END IF;
 IF NOT EXISTS(SELECT 1 FROM nova_evolution_forward_v1.evidence e WHERE e.entry_day=NEW.entry_day AND e.entry_open=NEW.entry_open AND e.digest=NEW.batch_digest AND e.stored_at<NEW.entry_open) THEN RAISE EXCEPTION 'missing parent observation'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER entry_admission BEFORE INSERT ON nova_paper_depth_v1.entry_evidence FOR EACH ROW EXECUTE FUNCTION nova_paper_depth_v1.admit();
REVOKE ALL ON FUNCTION nova_paper_depth_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_paper_depth_v1.entry_evidence FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_paper_depth_v1 TO nova_paper_depth_writer;
GRANT SELECT ON nova_paper_depth_v1.entry_evidence TO nova_paper_depth_writer;
GRANT INSERT(entry_day,entry_open,observed_at,batch_digest,digest,packed) ON nova_paper_depth_v1.entry_evidence TO nova_paper_depth_writer;
-- Parent is read-only; no permission to change candidate observations.
GRANT USAGE ON SCHEMA nova_evolution_forward_v1 TO nova_paper_depth_writer;
GRANT SELECT ON nova_evolution_forward_v1.evidence TO nova_paper_depth_writer;
COMMIT;
