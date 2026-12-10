"""Disposable PostgreSQL exit journal integration only."""
from pathlib import Path
from datetime import datetime,timedelta
import hashlib
import psycopg
from krx_publication import KST
import nova_paper_live_exit_store as m

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_paper_exit_writer:local_ci_exit_only@127.0.0.1:5432/nova_research"

def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_paper_exit_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_exit_only'")
        db.execute(Path("research_paper_exit_store_v1.sql").read_text().replace("DATE '2026-12-11'","DATE '2000-01-01'"))
    with psycopg.connect(ADMIN) as db:
        now=datetime.now(KST);op=now-timedelta(seconds=2)
        parent=db.execute(f"SELECT digest FROM {m.depth.PARENT} WHERE entry_day=%s",(op.date(),)).fetchone()
        assert parent is not None
        db.execute(f"UPDATE {m.depth.PARENT} SET entry_open=%s,prepared_at=%s,stored_at=%s WHERE entry_day=%s",
            (op,op-timedelta(seconds=5),op-timedelta(seconds=3),op.date()))
        db.execute(f"INSERT INTO {m.depth.TABLE}(entry_day,entry_open,observed_at,batch_digest,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)",
            (op.date(),op,now,parent[0],"a"*64,b"fixture"))
        db.execute("SET LOCAL ROLE nova_paper_exit_writer")
        assert db.execute(m.PERMISSIONS).fetchone()==(True,)
        raw=b"exit fixture";h=hashlib.sha256(raw).hexdigest()
        statement=f"INSERT INTO {m.TABLE}(entry_day,entry_digest,arm,symbol,seq,evaluated_at,digest,packed) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)"
        at=db.execute("SELECT clock_timestamp()").fetchone()[0]
        args=(op.date(),"a"*64,"breakout_next_open","005930.KS",1,at,h,raw)
        db.execute(statement,args)
        assert db.execute(f"SELECT count(*) FROM {m.TABLE}").fetchone()==(1,)
        for bad in ((op.date(),"b"*64,"breakout_next_open","005930.KS",2,at,h,raw),
                    (op.date(),"a"*64,"breakout_next_open","005930.KS",3,at,h,raw),
                    (op.date(),"a"*64,"breakout_next_open","005930.KS",2,at,h,raw)):
            try:
                with db.transaction():db.execute(statement,bad)
            except (psycopg.errors.RaiseException,psycopg.errors.CheckViolation,psycopg.errors.UniqueViolation):pass
            else:raise AssertionError("invalid journal accepted")
        db.rollback()
    for sql in (f"DELETE FROM {m.TABLE}",f"UPDATE {m.TABLE} SET digest=digest",
                f"TRUNCATE {m.TABLE}",f"INSERT INTO {m.TABLE}(stored_at) VALUES(now())",
                f"UPDATE {m.depth.TABLE} SET digest=digest",f"DELETE FROM {m.depth.PARENT}",
                "SELECT count(*) FROM nova_paper_risk_variant_v1.freezes",
                "SELECT count(*) FROM nova_atr_forward_v1.evidence"):
        try:
            with psycopg.connect(WRITER) as db:db.execute(sql)
        except psycopg.errors.InsufficientPrivilege:pass
        else:raise AssertionError("unexpected permission")
    report=m.preflight({m.KEY:WRITER+"?sslmode=require"},connect=lambda *a,**k:psycopg.connect(WRITER))
    assert report["state"]=="READ_ONLY_READY",report
    print("PAPER_EXIT_POSTGRES_PASS")
if __name__=="__main__":main()
