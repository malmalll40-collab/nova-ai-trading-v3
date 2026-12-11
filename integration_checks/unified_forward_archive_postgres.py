"""Disposable PostgreSQL 16: actual writer scope, commit/readback and cap.
Synthetic evidence only. Never connect to Neon or load credentials.
"""
from pathlib import Path
from datetime import timedelta
import hashlib
import psycopg
import nova_unified_forward_archive as a

ADMIN="postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_research"
WRITER="postgresql://nova_unified_forward_writer:local_ci_unified_only@127.0.0.1:5432/nova_research"
INSERT=f"INSERT INTO {a.TABLE}(decision_day,policy_sha256,capture_run_id,review_artifact_id,reviewed_at,digest,body) VALUES(%s,%s,%s,%s,%s,%s,%s)"

def conn(dsn):
    assert dsn==WRITER
    return psycopg.connect(dsn)

def reject(db,sql,args=None,errors=(psycopg.errors.InsufficientPrivilege,)):
    try:
        with db.transaction():db.execute(sql,args)
    except errors:pass
    else:raise AssertionError("unexpected SQL acceptance")

def main():
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("CREATE ROLE nova_unified_forward_writer LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'local_ci_unified_only'")
        db.execute(Path("research_unified_forward_archive_v1.sql").read_text())
        db.execute("CREATE SCHEMA nova_unified_ci_private")
        db.execute("CREATE TABLE nova_unified_ci_private.protected(id int)")
        now=db.execute("SELECT clock_timestamp()").fetchone()[0]
    # A synthetic past decision and synthetic maturity, not a real observation.
    days=[(now.date()-timedelta(days=30-i)).strftime("%Y%m%d") for i in range(10)]
    a.f.FIRST=days[0]
    empty=dict(signals=0,known=0,unknown=0,clean=0,adverse5=0,stress_mean=None,conservative=None)
    q=dict(state="AUTHENTICATED_SINGLE_RECEIPT_RESEARCH_ONLY",receipt_verified=True,run_id=42,decision_day=days[0],entry_day=days[1],exit_day=days[5],policy_sha256=a.f.digest(a.f.POLICY),capture_artifact_id=55,capture_artifact_sha256="b"*64,results={k:dict(empty) for k in a.m.ARMS},independent_performance_verified=False,**a.c.SAFETY)
    meta=dict(review_artifact_id=56,review_run_id=43,review_artifact_sha256="c"*64,reviewed_at=(now-timedelta(seconds=2)).isoformat(),head_sha="d"*40,reviewed_pin="e"*40)
    args=a.pack(q,meta,days)
    assert a.store(WRITER,args,days,connect=conn) is True
    assert a.store(WRITER,args,days,connect=conn) is False
    assert a.read(WRITER,days,connect=conn,expected_pin=meta["reviewed_pin"])==[q]
    try:a.read(WRITER,days,connect=conn,expected_pin="f"*40)
    except ValueError as exc:assert str(exc)=="ARCHIVE_PIN"
    else:raise AssertionError("different cohort pin accepted")
    conflict=dict(q,run_id=99)
    try:a.store(WRITER,a.pack(conflict,meta,days),days,connect=conn)
    except ValueError as exc:assert str(exc)=="CONFLICTING_DAY"
    else:raise AssertionError("conflicting report accepted")
    with conn(WRITER) as db:
        a.identity(db,False)
        for sql in (f"DELETE FROM {a.TABLE}",f"UPDATE {a.TABLE} SET digest=digest",f"TRUNCATE {a.TABLE}",
                    f"INSERT INTO {a.TABLE}(stored_at) VALUES(now())","SELECT * FROM nova_unified_ci_private.protected",
                    "CREATE TABLE nova_unified_forward_v1.unauthorized(id int)"):
            reject(db,sql)
        errors=(psycopg.errors.CheckViolation,psycopg.errors.UniqueViolation)
        reject(db,INSERT,args,errors)
        raw=b"synthetic SQL fixture"
        h=hashlib.sha256(raw).hexdigest()
        day=args[0]+timedelta(days=1)
        reject(db,INSERT,(day,args[1],100,100,now,"0"*64,raw),errors)
        reject(db,INSERT,(day,args[1],100,100,now+timedelta(days=1),h,raw),errors)
        for j in range(259):
            db.execute(INSERT,(day+timedelta(days=j),args[1],1000+j,2000+j,now,h,raw))
        assert db.execute(f"SELECT count(*) FROM {a.TABLE}").fetchone()==(260,)
        reject(db,INSERT,(day+timedelta(days=259),args[1],9999,9999,now,h,raw),(psycopg.errors.RaiseException,))
        db.rollback()
    assert a.read(WRITER,days,connect=conn)==[q]
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("GRANT USAGE ON SCHEMA nova_unified_ci_private TO nova_unified_forward_writer")
        db.execute("GRANT SELECT ON nova_unified_ci_private.protected TO nova_unified_forward_writer")
    try:a.read(WRITER,days,connect=conn)
    except ValueError as exc:assert str(exc)=="PERMISSIONS"
    else:raise AssertionError("cross-schema privileges accepted")
    with psycopg.connect(ADMIN,autocommit=True) as db:
        db.execute("REVOKE SELECT ON nova_unified_ci_private.protected FROM nova_unified_forward_writer")
        db.execute("REVOKE USAGE ON SCHEMA nova_unified_ci_private FROM nova_unified_forward_writer")
    assert a.read(WRITER,days,connect=conn)==[q]
    print("UNIFIED_FORWARD_ARCHIVE_POSTGRES_PASS")
if __name__=="__main__":main()
