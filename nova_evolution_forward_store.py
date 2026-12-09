"""Explicit insert-only future observation store; provision separately by owner.
No live DB access at import, no automatic activation or schema mutation.
"""
from nova_evolution_forward_batch import validate
from krx_publication import local
TABLE="nova_evolution_forward_v1.evidence"
LOCK=601576249

def persist(dsn,report):
    import psycopg
    now,op,packed,h=validate(report)
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET LOCAL statement_timeout='10s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_evolution_writer"):raise ValueError("WRITER_IDENTITY")
        if db.execute("SELECT pg_try_advisory_xact_lock(%s)",(LOCK,)).fetchone()!=(True,):raise ValueError("STORE_BUSY")
        actual=local(db.execute("SELECT clock_timestamp()").fetchone()[0])
        if not 0<=(actual-now).total_seconds()<=120 or actual>=op:raise ValueError("CLOCK_OR_LATE")
        if db.execute(f"SELECT 1 FROM {TABLE} WHERE entry_day=%s",(op.date(),)).fetchone():raise ValueError("IMMUTABLE_DAY_EXISTS")
        db.execute(f"INSERT INTO {TABLE}(entry_day,prepared_at,entry_open,digest,packed) VALUES(%s,%s,%s,%s,%s)",(op.date(),now,op,h,packed))
    with psycopg.connect(dsn,connect_timeout=5) as db:
        db.execute("SET TRANSACTION READ ONLY")
        db.execute("SET LOCAL statement_timeout='10s'")
        if db.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_evolution_writer"):raise ValueError("WRITER_IDENTITY")
        row=db.execute(f"SELECT digest,packed,stored_at FROM {TABLE} WHERE entry_day=%s",(op.date(),)).fetchone()
        if row is None or row[0]!=h or bytes(row[1])!=packed or not now<=local(row[2])<op:raise ValueError("READBACK")
    return dict(state="EVOLUTION_EVIDENCE_READBACK_OK",entry_day=op.date().isoformat(),digest=h,stored_at=row[2].isoformat(),observed_count=sum(len(q["receipts"]) for q in report["reports"].values()),missing_count=sum(len(q["unavailable"]) for q in report["reports"].values()),independent_observation_verified=False,orders_enabled=False,signal_authorized=False)
