"""Disposable PostgreSQL registry check. Synthetic payload tests SQL only."""
from pathlib import Path
import hashlib
from datetime import timedelta
import psycopg
import nova_paper_risk_variant_registry as r

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_paper_risk_variant_writer:local_ci_registry_only@127.0.0.1:5432/nova_research"

def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_paper_risk_variant_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_registry_only'")
        db.execute(Path("research_paper_risk_variant_registry_v1.sql").read_text())
    statement=f"INSERT INTO {r.TABLE}(policy_sha256,variant,freeze_sha256,frozen_at,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)"
    with psycopg.connect(WRITER) as db:
        assert db.execute(r.PERMISSIONS).fetchone()==(True,)
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
        raw=b"synthetic sql fixture";h=hashlib.sha256(raw).hexdigest()
        args=("a"*64,"half_slot","b"*64,now,h,raw)
        db.execute(statement,args)
        row=db.execute(f"SELECT stored_at,digest FROM {r.TABLE}").fetchone()
        assert row[1]==h and 0<=(row[0]-now).total_seconds()<=10
        for bad in [args,("a"*64,"regime_bracket","c"*64,now,"0"*64,raw),
                    ("a"*64,"regime_bracket","c"*64,now-timedelta(seconds=11),h,raw)]:
            try:
                with db.transaction():db.execute(statement,bad)
            except (psycopg.errors.UniqueViolation,psycopg.errors.CheckViolation):pass
            else:raise AssertionError("unexpected registry acceptance")
        db.rollback()
    for sql in (f"DELETE FROM {r.TABLE}",f"UPDATE {r.TABLE} SET digest=digest",
        f"TRUNCATE {r.TABLE}",f"INSERT INTO {r.TABLE}(stored_at) VALUES(now())",
        "SELECT count(*) FROM nova_paper_depth_v1.entry_evidence",
        "SELECT count(*) FROM nova_evolution_forward_v1.evidence",
        "SELECT count(*) FROM nova_paper_challenger_v1.freezes",
        "CREATE TABLE nova_paper_risk_variant_v1.unauthorized(id int)"):
        try:
            with psycopg.connect(WRITER) as db:db.execute(sql)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError("unexpected registry privilege")
    print("PAPER_RISK_VARIANT_REGISTRY_POSTGRES_PASS")
if __name__=="__main__":main()
