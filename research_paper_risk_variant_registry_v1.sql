-- Owner-reviewed provisioning only; never called by startup.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_paper_risk_variant_writer' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_paper_risk_variant_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_paper_risk_variant_v1;
REVOKE ALL ON SCHEMA nova_paper_risk_variant_v1 FROM PUBLIC;
CREATE TABLE nova_paper_risk_variant_v1.freezes(
 policy_sha256 text NOT NULL CHECK(policy_sha256 ~ '^[0-9a-f]{64}$'),
 variant text NOT NULL CHECK(variant IN ('half_slot','up_side_only','regime_bracket','half_slot_regime_bracket')),
 freeze_sha256 text NOT NULL UNIQUE CHECK(freeze_sha256 ~ '^[0-9a-f]{64}$'),
 frozen_at timestamptz NOT NULL,
 digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$'),
 packed bytea NOT NULL CHECK(octet_length(packed) BETWEEN 1 AND 262144),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(policy_sha256,variant),
 CHECK(frozen_at<=stored_at AND stored_at-frozen_at<=interval '10 seconds'),
 CHECK((stored_at AT TIME ZONE 'Asia/Seoul')::date=(frozen_at AT TIME ZONE 'Asia/Seoul')::date),
 CHECK(encode(sha256(packed),'hex')=digest)
);
CREATE FUNCTION nova_paper_risk_variant_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(601576249);
 IF (SELECT count(*) FROM nova_paper_risk_variant_v1.freezes)>=16 THEN RAISE EXCEPTION 'variant registry cap'; END IF;
 IF pg_database_size(current_database())+octet_length(NEW.packed)+16777216>367001600 THEN RAISE EXCEPTION 'variant storage guard'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER freeze_admission BEFORE INSERT ON nova_paper_risk_variant_v1.freezes FOR EACH ROW EXECUTE FUNCTION nova_paper_risk_variant_v1.admit();
REVOKE ALL ON FUNCTION nova_paper_risk_variant_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_paper_risk_variant_v1.freezes FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_paper_risk_variant_v1 TO nova_paper_risk_variant_writer;
GRANT SELECT ON nova_paper_risk_variant_v1.freezes TO nova_paper_risk_variant_writer;
GRANT INSERT(policy_sha256,variant,freeze_sha256,frozen_at,digest,packed) ON nova_paper_risk_variant_v1.freezes TO nova_paper_risk_variant_writer;
COMMIT;
