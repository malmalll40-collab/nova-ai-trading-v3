-- Owner-reviewed provisioning only. Separate append-only research journal.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'nova_research' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_paper_exit_writer' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted writer required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_paper_exit_writer')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
CREATE SCHEMA nova_paper_exit_v1;
REVOKE ALL ON SCHEMA nova_paper_exit_v1 FROM PUBLIC;
CREATE TABLE nova_paper_exit_v1.events(
 entry_day date NOT NULL CHECK(entry_day>=DATE '2026-12-11'),
 entry_digest text NOT NULL CHECK(entry_digest ~ '^[0-9a-f]{64}$'),
 arm text NOT NULL CHECK(arm IN ('breakout_next_open','breakout_limit_half_atr','side_release_next_open')),
 symbol text NOT NULL CHECK(symbol ~ '^[0-9]{6}[.](KS|KQ)$'),
 seq integer NOT NULL CHECK(seq BETWEEN 1 AND 1000),
 evaluated_at timestamptz NOT NULL,
 digest text NOT NULL UNIQUE CHECK(digest ~ '^[0-9a-f]{64}$'),
 packed bytea NOT NULL CHECK(octet_length(packed) BETWEEN 1 AND 16384),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(entry_day,arm,symbol,seq),
 CHECK(evaluated_at<=stored_at AND stored_at-evaluated_at<=interval '10 seconds'),
 CHECK((evaluated_at AT TIME ZONE 'Asia/Seoul')::date BETWEEN entry_day AND entry_day+14),
 CHECK(encode(sha256(packed),'hex')=digest)
);
CREATE FUNCTION nova_paper_exit_v1.admit() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
DECLARE last_seq integer; last_at timestamptz;
BEGIN
 PERFORM pg_advisory_xact_lock(601576249);
 IF (SELECT count(*) FROM nova_paper_exit_v1.events)>=3000 THEN RAISE EXCEPTION 'exit evidence cap'; END IF;
 IF pg_database_size(current_database())+octet_length(NEW.packed)+16777216>367001600 THEN RAISE EXCEPTION 'exit storage guard'; END IF;
 IF NOT EXISTS(SELECT 1 FROM nova_paper_depth_v1.entry_evidence e WHERE e.entry_day=NEW.entry_day AND e.digest=NEW.entry_digest AND e.stored_at<=NEW.evaluated_at) THEN RAISE EXCEPTION 'missing entry'; END IF;
 SELECT seq,evaluated_at INTO last_seq,last_at FROM nova_paper_exit_v1.events WHERE entry_day=NEW.entry_day AND arm=NEW.arm AND symbol=NEW.symbol ORDER BY seq DESC LIMIT 1;
 IF NEW.seq<>coalesce(last_seq,0)+1 OR (last_at IS NOT NULL AND NEW.evaluated_at<=last_at) THEN RAISE EXCEPTION 'exit sequence'; END IF;
 NEW.stored_at=clock_timestamp();
 RETURN NEW;
END $$;
CREATE TRIGGER exit_admission BEFORE INSERT ON nova_paper_exit_v1.events FOR EACH ROW EXECUTE FUNCTION nova_paper_exit_v1.admit();
REVOKE ALL ON FUNCTION nova_paper_exit_v1.admit() FROM PUBLIC;
REVOKE ALL ON TABLE nova_paper_exit_v1.events FROM PUBLIC;
GRANT USAGE ON SCHEMA nova_paper_exit_v1,nova_paper_depth_v1,nova_evolution_forward_v1 TO nova_paper_exit_writer;
GRANT SELECT ON nova_paper_exit_v1.events,nova_paper_depth_v1.entry_evidence,nova_evolution_forward_v1.evidence TO nova_paper_exit_writer;
GRANT INSERT(entry_day,entry_digest,arm,symbol,seq,evaluated_at,digest,packed) ON nova_paper_exit_v1.events TO nova_paper_exit_writer;
COMMIT;
