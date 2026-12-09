"""Disposable CI PostgreSQL schema/permission check; never production."""
from pathlib import Path
from datetime import datetime,timedelta
import psycopg
from krx_publication import KST
import nova_paper_depth_store as s

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_paper_depth_writer:local_ci_depth_only@127.0.0.1:5432/nova_research"

def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_paper_depth_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_depth_only'")
        sql=Path("research_paper_depth_store_v1.sql").read_text()
        assert sql.count("DATE '2026-12-11'")==1
        db.execute(sql.replace("DATE '2026-12-11'","DATE '2000-01-01'"))
    # The preceding disposable evolution test created a synthetic parent.
    # Adjust its clock only inside this rollback-only CI transaction, to
    # exercise actual trigger/constraints without sleeping or backdating live data.
    with psycopg.connect(ADMIN) as db:
        now=datetime.now(KST);op=now-timedelta(seconds=2)
        assert op.date()==now.date()
        parent=db.execute(f"SELECT digest FROM {s.PARENT} WHERE entry_day=%s",(op.date(),)).fetchone()
        assert parent is not None
        db.execute(f"UPDATE {s.PARENT} SET entry_open=%s,prepared_at=%s,stored_at=%s WHERE entry_day=%s",
                   (op,op-timedelta(seconds=5),op-timedelta(seconds=3),op.date()))
        db.execute("SET LOCAL ROLE nova_paper_depth_writer")
        s.identity(db)
        args=(op.date(),op,now,parent[0],"a"*64,b"fixture")
        statement=f"INSERT INTO {s.TABLE}(entry_day,entry_open,observed_at,batch_digest,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)"
        db.execute(statement,args)
        row=db.execute(f"SELECT batch_digest,stored_at FROM {s.TABLE} WHERE entry_day=%s",(op.date(),)).fetchone()
        assert row[0]==parent[0] and 0<=(row[1]-now).total_seconds()<=10
        try:
            with db.transaction():db.execute(statement,args)
        except psycopg.errors.UniqueViolation:pass
        else:raise AssertionError("duplicate accepted")
        db.rollback()
    with psycopg.connect(WRITER) as db:
        s.identity(db)
        assert db.execute(f"SELECT count(*) FROM {s.TABLE}").fetchone()==(0,)
        assert db.execute(f"SELECT count(*) FROM {s.PARENT}").fetchone()[0]>=1
    for sql in (f"DELETE FROM {s.TABLE}",f"UPDATE {s.TABLE} SET digest=digest",f"TRUNCATE {s.TABLE}",
                f"INSERT INTO {s.TABLE}(stored_at) VALUES(now())",f"UPDATE {s.PARENT} SET digest=digest",
                f"DELETE FROM {s.PARENT}","CREATE TABLE nova_paper_depth_v1.unauthorized(id int)",
                "SELECT count(*) FROM nova_atr_forward_v1.evidence"):
        try:
            with psycopg.connect(WRITER) as db:db.execute(sql)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError("unexpected privilege")
    import nova_paper_depth_preflight as preflight
    # Local CI transport only; configuration identity/TLS parsing remains tested.
    fixture_dsn=WRITER+"?sslmode=require"
    report=preflight.run({preflight.KEY:fixture_dsn},connect=lambda *a,**k:psycopg.connect(WRITER,connect_timeout=5))
    assert report["state"]=="READ_ONLY_READY",report
    print("PAPER_DEPTH_STORE_POSTGRES_PASS: immutable admission, parent linkage, database clock, isolated permissions")
if __name__=="__main__":main()
