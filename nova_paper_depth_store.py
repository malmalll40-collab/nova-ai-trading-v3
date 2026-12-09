"""Explicit depth evidence writer; never provisions, schedules or places orders.
Source books and archive must be independently verified before invocation.
"""
import hashlib
import json
from datetime import date, datetime
from krx_publication import local
from nova_paper_cloud_ledger import require,stamp
import nova_paper_depth_receipt as entry

TABLE="nova_paper_depth_v1.entry_evidence"
PARENT="nova_evolution_forward_v1.evidence"
LOCK=601576249
MAX_BYTES=262144

def canonical(obj):
    raw=json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    require(0<len(raw)<=MAX_BYTES,"SIZE")
    return raw,hashlib.sha256(raw).hexdigest()

def pack(rows,sessions,now,source_days,source_times,books):
    got=entry.freeze(rows,sessions,now,source_days,source_times,books)
    require(got["state"]=="RESEARCH_RECEIPT_READY","ENTRY_NOT_READY")
    receipt=got["receipt"]
    day=date.fromisoformat(receipt["entry_day"])
    op=local(rows[-1][2]);obs=local(now)
    require(day==op.date() and 0<=(obs-op).total_seconds()<=60,"ENTRY_WINDOW")
    require(receipt["batch_digest"]==rows[-1][3],"PARENT_DIGEST")
    raw,h=canonical(dict(receipt=receipt,books=books))
    return day,op,obs,receipt["batch_digest"],h,raw

def identity(db):
    require(db.execute("SELECT current_database(),current_user").fetchone()==
            ("nova_research","nova_paper_depth_writer"),"WRITER_IDENTITY")

def read_batch(row,rows,sessions,source_days,source_times):
    day,op,obs,parent,h,packed,stored=row
    raw=bytes(packed)
    require(0<len(raw)<=MAX_BYTES and hashlib.sha256(raw).hexdigest()==h,"DIGEST")
    q=json.loads(raw)
    require(set(q)=={"receipt","books"} and canonical(q)==(raw,h),"CANONICAL")
    require(0<=(local(obs)-local(op)).total_seconds()<=60 and
            0<=(local(stored)-local(obs)).total_seconds()<=10 and
            0<=(local(stored)-local(op)).total_seconds()<=60,"CLOCK_OR_LATE")
    receipt=q["receipt"]
    require(day==local(op).date() and day==date.fromisoformat(receipt["entry_day"]) and
            stamp(receipt["observed_at"])==local(obs) and
            parent==receipt["batch_digest"] and parent==rows[-1][3] and
            local(rows[-1][2])==local(op),"SCOPE")
    require(entry.verify(receipt,rows,sessions,source_days,source_times,q["books"])["state"]=="RECEIPT_MATCH","RECEIPT")
    return q

def persist(dsn,rows,sessions,now,source_days,source_times,books,*,enabled=False):
    require(enabled is True,"DISABLED")
    day,op,obs,parent,h,raw=pack(rows,sessions,now,source_days,source_times,books)
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as db:
        identity(db)
        db.execute("SET LOCAL statement_timeout='5s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        require(db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()==(True,),"STORE_BUSY")
        actual=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        require(0<=(actual-obs).total_seconds()<=10 and 0<=(actual-op).total_seconds()<=60,"CLOCK_OR_LATE")
        require(db.execute(f"SELECT 1 FROM {PARENT} WHERE entry_day=%s AND entry_open=%s AND digest=%s AND stored_at<entry_open",(day,op,parent)).fetchone()==(1,),"PARENT_MISSING")
        require(db.execute(f"SELECT 1 FROM {TABLE} WHERE entry_day=%s",(day,)).fetchone() is None,"IMMUTABLE_DAY_EXISTS")
        db.execute(f"INSERT INTO {TABLE}(entry_day,entry_open,observed_at,batch_digest,digest,packed) VALUES(%s,%s,%s,%s,%s,%s)",(day,op,obs,parent,h,raw))
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        identity(db)
        db.execute("SET LOCAL statement_timeout='5s'")
        row=db.execute(f"SELECT entry_day,entry_open,observed_at,batch_digest,digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s",(day,)).fetchone()
        require(row is not None and row[4]==h and bytes(row[5])==raw,"READBACK")
        read_batch(row,rows,sessions,source_days,source_times)
    return dict(state="DEPTH_EVIDENCE_READBACK_OK",entry_day=day.isoformat(),digest=h,
                stored_at=row[-1].isoformat(),virtual_only=True,orders_enabled=False,
                actual_fill_verified=False,independent_performance_verified=False,
                execution_authorized=False,account_mutation=False,provider_calls=0)

def audit(row,rows,frames,sessions,now,source_days,source_times):
    """Read-only outcome replay of a stored entry, not a live exit executor."""
    from nova_paper_depth_exit_replay import evaluate
    q=read_batch(row,rows,sessions,source_days,source_times)
    return evaluate(q["receipt"],rows,frames,sessions,now,source_days,source_times,q["books"])
