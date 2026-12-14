-- Owner-reviewed provisioning only; never run at startup or by a scheduled job.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_unified_forward_writer' AND rolcanlogin AND NOT (rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_unified_forward_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_unified_forward_v1;
REVOKE ALL ON SCHEMA nova_unified_forward_v1 FROM PUBLIC;
CREATE TABLE nova_unified_forward_v1.daily_review(
 decision_day date PRIMARY KEY,
 policy_sha256 text NOT NULL CHECK(policy_sha256 ~ '^[0-9a-f]{64}$'),
 capture_run_id bigint NOT NULL UNIQUE CHECK(capture_run_id>0),
 review_artifact_id bigint NOT NULL UNIQUE CHECK(review_artifact_id>0),
 reviewed_at timestamptz NOT NULL,
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 body bytea NOT NULL CHECK(octet_length(body) BETWEEN 1 AND 8192),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(reviewed_at<=stored_at),
 CHECK(encode(sha256(body),'hex')=digest)
);
CREATE FUNCTION nova_unified_forward_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576487);
 IF (SELECT count(*) FROM nova_unified_forward_v1.daily_review)>=260 THEN RAISE EXCEPTION 'registry cap'; END IF;
 IF pg_database_size(current_database())+octet_length(NEW.body)+16777216>367001600 THEN RAISE EXCEPTION 'registry storage guard'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER daily_admission BEFORE INSERT ON nova_unified_forward_v1.daily_review FOR EACH ROW EXECUTE FUNCTION nova_unified_forward_v1.admit();
REVOKE ALL ON FUNCTION nova_unified_forward_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_unified_forward_v1.daily_review FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_unified_forward_v1 TO nova_unified_forward_writer;
GRANT SELECT ON nova_unified_forward_v1.daily_review TO nova_unified_forward_writer;
GRANT INSERT(decision_day,policy_sha256,capture_run_id,review_artifact_id,reviewed_at,digest,body) ON nova_unified_forward_v1.daily_review TO nova_unified_forward_writer;
COMMIT;
