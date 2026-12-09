"""Disposable PostgreSQL admission/permission test, never uses production DSNs."""
from pathlib import Path
from datetime import datetime,timedelta,date
from unittest.mock import patch
import psycopg
from krx_publication import KST
import nova_evolution_forward_batch as b
import nova_evolution_forward_contract as f
import nova_evolution_forward_store as s
import nova_evolution_forward_outcomes as o
ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_evolution_writer:local_ci_evolution_only@127.0.0.1:5432/nova_research"

def reject(fn,reason):
    try:fn()
    except ValueError as e:assert str(e)==reason,(str(e),reason)
    else:raise AssertionError("unexpected admission")

def forbidden(sql):
    try:
        with psycopg.connect(WRITER) as db:db.execute(sql)
    except psycopg.errors.InsufficientPrivilege:pass
    else:raise AssertionError("unexpected privilege")

def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_evolution_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_evolution_only'")
        # The disposable clock may precede the fixed start. Only this test's
        # schema copy changes that date; the tracked provisioning SQL is untouched.
        sql=Path("research_evolution_forward_store_v1.sql").read_text()
        assert sql.count("DATE '2026-12-11'")==1
        db.execute(sql.replace("DATE '2026-12-11'","DATE '2000-01-01'"))
    now=datetime.now(KST);op=now+timedelta(minutes=5)
    if now.date()!=op.date():raise ValueError("CI_CLOCK_NEAR_MIDNIGHT")
    day=(now.date()-timedelta(days=1)).isoformat();proof=[[day.replace("-",""),"a"*64]]
    codes={m:[f"{m}{i:04d}" for i in range(400)] for m in b.PANEL_SHA}
    def panel(m,c):
        assert list(c)==codes[m]
    q=dict(state="EVOLUTION_PREPARED_RESEARCH_ONLY",policy_sha256=f.POLICY_SHA,archive_sha256=f.digest(dict(history=b.STOCK_SHA,days=proof)),source_days=proof,prepared_at=now.isoformat(),entry_open=op.isoformat(),entry_day=op.date().isoformat(),asof=day,reports={m:dict(receipts=[],unavailable=c,panel_count=400) for m,c in codes.items()},signal_authorized=False,orders_enabled=False,independent_observation_verified=False)
    with patch.object(f,"ANCHOR",date(2000,1,1)),patch.object(b,"verify_panel",panel):
        reject(lambda:s.persist(ADMIN,q),"WRITER_IDENTITY")
        got=s.persist(WRITER,q)
        assert got["state"]=="EVOLUTION_EVIDENCE_READBACK_OK" and got["missing_count"]==800
        reject(lambda:s.persist(WRITER,q),"IMMUTABLE_DAY_EXISTS")
        with psycopg.connect(WRITER) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            row=db.execute(f"SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {s.TABLE}").fetchone()
            assert o.read_batch(row)==q
        old=dict(q,prepared_at=(now-timedelta(minutes=3)).isoformat())
        reject(lambda:s.persist(WRITER,old),"CLOCK_OR_LATE")
    for sql in (f"DELETE FROM {s.TABLE}",f"UPDATE {s.TABLE} SET digest=digest",f"TRUNCATE {s.TABLE}",f"INSERT INTO {s.TABLE}(stored_at) VALUES(now())","CREATE TABLE nova_evolution_forward_v1.unauthorized(id int)","SELECT count(*) FROM nova_atr_forward_v1.evidence","SELECT count(*) FROM nova_atr_down_v1.evidence"):
        forbidden(sql)
    with psycopg.connect(ADMIN) as db:
        assert db.execute("SELECT has_table_privilege('nova_atr_writer','nova_evolution_forward_v1.evidence','SELECT,INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,)
    print("EVOLUTION_STORE_POSTGRES_PASS: database clock, duplicate admission, exact readback, restricted role, no cross-lane access")
if __name__=="__main__":main()
