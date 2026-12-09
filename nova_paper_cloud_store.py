"""Dedicated append-only paper storage. No HTTP route or runtime activation.

The service caller must authenticate and authorize account access before using
these functions. Never accept a DSN or owner scope from a browser request.
"""
from nova_paper_cloud_ledger import account,event,replay,require,identity,integer,MAX_EVENTS
from datetime import datetime,timezone
from psycopg.types.json import Jsonb

def connect(dsn):
    import psycopg
    db=psycopg.connect(dsn,connect_timeout=5)
    try:
        require(db.execute("SELECT current_user,current_database()").fetchone()==("nova_paper_writer","nova_paper"),"WRITER_IDENTITY")
        db.execute("SET LOCAL statement_timeout='5s'")
        return db
    except Exception:
        db.close();raise

def lock(db,aid):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,602976410))",(aid,))

def read(db,aid):
    row=db.execute("SELECT config FROM nova_paper_v1.account WHERE account_id=%s",(aid,)).fetchone()
    require(row is not None,"NO_ACCOUNT")
    a=row[0];require(a["account_id"]==aid,"ACCOUNT_ID")
    rows=db.execute("SELECT seq,event_id::text,body FROM nova_paper_v1.event WHERE account_id=%s ORDER BY seq LIMIT 2001",(aid,)).fetchall()
    require(len(rows)<=MAX_EVENTS and all(i==seq and eid==body.get("event_id") for i,(seq,eid,body) in enumerate(rows,1)),"LEDGER")
    events=[r[2] for r in rows]
    return a,events,replay(a,events)

def create(dsn,aid,strategy,capital,buy_bps,sell_bps):
    identity(aid)
    with connect(dsn) as db:
        lock(db,aid)
        require(db.execute("SELECT 1 FROM nova_paper_v1.account WHERE account_id=%s",(aid,)).fetchone() is None,"ACCOUNT_EXISTS")
        now=db.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc).isoformat()
        a=account(aid,strategy,capital,buy_bps,sell_bps,now)
        db.execute("INSERT INTO nova_paper_v1.account(account_id,config) VALUES(%s,%s)",(aid,Jsonb(a)))
        return read(db,aid)[2]

def snapshot(dsn,aid):
    identity(aid)
    with connect(dsn) as db:
        lock(db,aid)
        return read(db,aid)[2]

def detail(dsn,aid):
    identity(aid)
    with connect(dsn) as db:
        lock(db,aid)
        a,events,state=read(db,aid)
        return dict(account=a,state=state,recent_events=events[-100:],event_count=len(events),
                    virtual_only=True,orders_enabled=False)

def append(dsn,aid,expected_version,eid,kind,symbol,qty,price):
    identity(aid);identity(eid);require(integer(expected_version,0,MAX_EVENTS),"VERSION")
    with connect(dsn) as db:
        lock(db,aid)
        a,events,old=read(db,aid)
        prior=next((x for x in events if x["event_id"]==eid),None)
        if prior is not None:
            require(event(eid,kind,symbol,qty,price,prior["at"])==prior,"IDEMPOTENCY_CONFLICT")
            return dict(old,idempotent=True)
        require(len(events)==expected_version,"VERSION_CONFLICT")
        require(len(events)<MAX_EVENTS,"EVENT_LIMIT")
        now=db.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc).isoformat()
        e=event(eid,kind,symbol,qty,price,now);replay(a,events+[e])
        db.execute("INSERT INTO nova_paper_v1.event(account_id,seq,event_id,body) VALUES(%s,%s,%s,%s)",(aid,len(events)+1,eid,Jsonb(e)))
        return dict(read(db,aid)[2],idempotent=False)
