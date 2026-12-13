-- Apply only to nova_research after dedicated role creation and review.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_sre_night_claim_writer' AND rolcanlogin AND NOT(rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)) THEN RAISE EXCEPTION 'restricted claim role required'; END IF;
END $$;
CREATE SCHEMA nova_sre_night_v2;
REVOKE ALL ON SCHEMA nova_sre_night_v2 FROM PUBLIC;
CREATE TABLE nova_sre_night_v2.claim(
 day date NOT NULL CHECK(day BETWEEN DATE '2026-12-11' AND DATE '2026-12-30'),
 lane text NOT NULL CHECK(lane IN ('atr','evolution')),
 claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(day,lane),
 CHECK((claimed_at AT TIME ZONE 'Asia/Seoul')::date=day),
 CHECK((claimed_at AT TIME ZONE 'Asia/Seoul')::time>=TIME '22:35' AND (claimed_at AT TIME ZONE 'Asia/Seoul')::time<TIME '23:20')
);
REVOKE ALL ON TABLE nova_sre_night_v2.claim FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_sre_night_v2 TO nova_sre_night_claim_writer;
GRANT SELECT ON nova_sre_night_v2.claim TO nova_sre_night_claim_writer;
GRANT INSERT(day,lane) ON nova_sre_night_v2.claim TO nova_sre_night_claim_writer;
COMMIT;
