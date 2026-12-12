"""Disposable PostgreSQL test; never connects to Neon."""
from pathlib import Path
import psycopg
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_sre_night_claim_writer:local_ci_night_only@127.0.0.1:5432/nova_research"
TABLE="nova_sre_night_v2.claim"
def denied(sql):
    try:
        with psycopg.connect(WRITER) as db:db.execute(sql)
    except psycopg.errors.InsufficientPrivilege:return
    raise AssertionError("unexpected permission")
def invalid(sql):
    try:
        with psycopg.connect(ADMIN) as db:db.execute(sql)
    except psycopg.errors.CheckViolation:return
    raise AssertionError("invalid claim accepted")
def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_sre_night_claim_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_night_only'")
        db.execute(Path("research_sre_night_v2.sql").read_text())
    invalid(f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2026-12-11','atr','2026-12-11T22:34:59+09:00')")
    invalid(f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2026-12-11','atr','2026-12-11T23:20:00+09:00')")
    invalid(f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2026-12-11','atr','2026-12-12T22:40:00+09:00')")
    invalid(f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2026-12-11','unknown','2026-12-11T22:40:00+09:00')")
    invalid(f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2027-01-04','atr','2027-01-04T22:40:00+09:00')")
    # Freeze the default ONLY in disposable CI, to exercise unique claims
    # regardless of CI time. Production SQL is installed unchanged above.
    with psycopg.connect(ADMIN) as db:
        db.execute(f"ALTER TABLE {TABLE} ALTER COLUMN claimed_at SET DEFAULT TIMESTAMPTZ '2026-12-11 22:40:00+09'")
    insert=f"INSERT INTO {TABLE}(day,lane) VALUES('2026-12-11',%s) ON CONFLICT DO NOTHING RETURNING lane"
    with psycopg.connect(WRITER) as db:
        assert db.execute(insert,("atr",)).fetchone()==("atr",)
    with psycopg.connect(WRITER) as db:
        assert db.execute(insert,("atr",)).fetchone() is None
        assert db.execute(insert,("evolution",)).fetchone()==("evolution",)
    with psycopg.connect(WRITER) as db:
        assert db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()==(2,)
    for sql in (f"UPDATE {TABLE} SET lane=lane",f"DELETE FROM {TABLE}",f"TRUNCATE {TABLE}",
                f"INSERT INTO {TABLE}(day,lane,claimed_at) VALUES('2026-12-11','atr',now())",
                "CREATE TABLE nova_sre_night_v2.illegal(x int)",
                "SELECT count(*) FROM nova_atr_forward_v1.evidence"):
        denied(sql)
    print("SRE_NIGHT_CLAIM_POSTGRES_PASS")
if __name__=="__main__":main()
