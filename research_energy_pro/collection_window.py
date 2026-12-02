"""Historical collection, 20:00 session day through 19:59 next calendar day. No signal or order path."""
import os
import json
import argparse
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
COOLDOWN = timedelta(hours=2)
MAX_ATTEMPTS = 2
ONE_OFF_DAY = "2026-12-02"

def one_off_allowed(now,day):
    now=now.astimezone(KST)
    return day==ONE_OFF_DAY and now.date().isoformat()==day and (now.hour,now.minute)>=(20,15)

def session(now, days):
    if now.tzinfo is None:
        raise ValueError("timezone required")
    if not isinstance(days,list) or not days or days != sorted(set(days)):
        raise ValueError("invalid reviewed calendar")
    if any(date.fromisoformat(d).isoformat()!=d or date.fromisoformat(d).weekday()>=5 for d in days):
        raise ValueError("invalid session")
    now=now.astimezone(KST)
    if now.hour>=20:
        day=now.date()
    else:
        day=now.date()-timedelta(days=1)
    iso=day.isoformat()
    return iso if iso in days and iso> "2026-11-25" else None

def scheduled_slot(now,schedule):
    now=now.astimezone(KST)
    # Legacy delayed pre-publication schedules are intentionally rejected.
    if schedule=="15 11 * * 1-5":
        return now.weekday()<5 and (now.hour,now.minute)>=(20,15)
    if schedule=="15 23 * * 1-5":
        return 1<=now.weekday()<=5 and (8,15)<=(now.hour,now.minute)<(20,0)
    return False

def retry_number(rows,now):
    if [r[0] for r in rows]!=list(range(1,len(rows)+1)) or len(rows)>=MAX_ATTEMPTS:
        return None
    if rows and (any(r[1]!="PUBLICATION_PENDING" or r[2] is None for r in rows) or now-rows[-1][2]<COOLDOWN):
        return None
    return len(rows)+1

def run(db,day,days,key,collect,verify,pending_type,Jsonb,clock_reader=None,first_only=False,interactive=False):
    def check(c):
        if c.execute("SELECT current_database(),current_user").fetchone()!=("nova_research","nova_volume_collector"):
            raise ValueError("restricted identity required")
        c.execute("SET LOCAL statement_timeout='15s'" if interactive else "SET LOCAL statement_timeout='60s'")
        if interactive:c.execute("SET LOCAL lock_timeout='2s'")
    with db() as c:
        check(c)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("nova-volume-window:"+day,))
        now=c.execute("SELECT clock_timestamp()").fetchone()[0] if clock_reader is None else clock_reader(c)
        if session(now,days)!=day or (first_only and not one_off_allowed(now,day)):
            return dict(status="WINDOW_EXPIRED")
        old=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(day,)).fetchone()
        if old:
            return dict(status="EXISTING_SNAPSHOT_READBACK_OK",**verify(c,day,old[0]))
        rows=c.execute("SELECT attempt_no,state,finished_at FROM nova_volume_stage.window_attempt WHERE day=%s ORDER BY attempt_no",(day,)).fetchall()
        if first_only and rows:
            return dict(status="FIRST_ATTEMPT_ALREADY_RECORDED")
        n=retry_number(rows,now)
        if n is None:
            return dict(status="RETRY_BLOCKED")
        if not rows:
            claim=c.execute("INSERT INTO nova_volume_stage.collection_attempt(day) VALUES(%s) ON CONFLICT DO NOTHING RETURNING day",(day,)).fetchone()
            if not claim:
                return dict(status="LEGACY_CLAIM_REQUIRES_REVIEW")
        c.execute("INSERT INTO nova_volume_stage.window_attempt(day,attempt_no,state) VALUES(%s,%s,'CLAIMED')",(day,n))
    def finish(c,state):
        if c.execute("UPDATE nova_volume_stage.window_attempt SET state=%s,finished_at=now() WHERE day=%s AND attempt_no=%s AND state='CLAIMED'",(state,day,n)).rowcount!=1:
            raise ValueError("claim lost")
    try:
        stocks,indices,digest=collect(day.replace("-",""),key)
    except pending_type:
        with db() as c:
            check(c)
            finish(c,"PUBLICATION_PENDING")
        return dict(status="PUBLICATION_PENDING",attempt=n)
    except Exception:
        with db() as c:
            check(c)
            finish(c,"UNCERTAIN")
        return dict(status="UNCERTAIN",attempt=n)
    with db() as c:
        check(c)
        c.execute("INSERT INTO nova_volume_stage.snapshot(day,digest) VALUES(%s,%s)",(day,digest))
        with c.cursor() as cur:
            cur.executemany("INSERT INTO nova_volume_stage.stock(day,code,market,payload) VALUES(%s,%s,%s,%s)",[(day,r["ISU_CD"],r["market"],Jsonb(r)) for r in stocks])
            cur.executemany("INSERT INTO nova_volume_stage.market_index(day,market,payload) VALUES(%s,%s,%s)",[(day,r["market"],Jsonb(r)) for r in indices])
        verify(c,day,digest)
        finish(c,"COMMITTED")
    with db() as c:
        c.execute("SET TRANSACTION READ ONLY")
        check(c)
        result=verify(c,day,digest)
    return dict(status="HISTORICAL_STAGE_COMMIT_READBACK_OK",attempt=n,**result)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--self-test",action="store_true")
    if a.parse_args().self_test:
        self_test()
        return
    try:
        result=execute(os.environ)
    except ModuleNotFoundError as exc:
        result=dict(status="IMPORT_BLOCKED",error_type=type(exc).__name__)
    except Exception as exc:
        result=dict(status="BLOCKED_OR_UNCERTAIN",error_type=type(exc).__name__)
    result.update(orders_enabled=False,prospective_activation=False)
    print(json.dumps(result))
    if result["status"] not in ("HISTORICAL_STAGE_COMMIT_READBACK_OK","EXISTING_SNAPSHOT_READBACK_OK"):
        raise SystemExit(1)

def execute(env):
    if env.get("NOVA_VOLUME_COLLECTION_ENABLED")!="1":
        return dict(status="DISABLED")
    days=json.loads(env.get("NOVA_VOLUME_SESSION_DATES","[]"))
    now=datetime.now(KST)
    schedule=env.get("NOVA_COLLECTION_SCHEDULE","")
    # Reject a delayed scheduled job that crosses into the other time slot.
    if schedule and not scheduled_slot(now,schedule):
        return dict(status="SCHEDULE_SLOT_EXPIRED")
    day=session(now,days)
    if day is None:
        return dict(status="OUTSIDE_WINDOW_OR_SESSION")
    explicit=env.get("NOVA_COLLECTION_ONE_OFF_DAY","")
    if explicit and (schedule or explicit!=day or not one_off_allowed(now,explicit)):
        return dict(status="ONE_OFF_WINDOW_EXPIRED")
    key=env.get("NOVA_KRX_AUTH_KEY")
    dsn=env.get("NOVA_VOLUME_RESEARCH_DSN")
    if not key or not dsn:
        return dict(status="NOT_CONFIGURED")
    from psycopg import connect
    from psycopg.conninfo import conninfo_to_dict
    from psycopg.types.json import Jsonb
    from research_v30.forward_krx_daily import PublicationPending
    from research_v30.volume_daily_stage import collect,verify
    p=conninfo_to_dict(dsn)
    if (p.get("dbname")!="nova_research" or p.get("user")!="nova_volume_collector"
        or not p.get("host","").endswith(".neon.tech") or "," in p.get("host","")
        or p.get("hostaddr") or p.get("sslmode") not in ("require","verify-ca","verify-full")):
        raise ValueError("restricted TLS DSN required")
    result=run(lambda:connect(dsn,connect_timeout=10),day,days,key,collect,verify,PublicationPending,Jsonb,first_only=bool(explicit))
    return dict(day=day,**result)

def self_test():
    days=["2026-12-01","2026-12-02","2026-12-04","2026-12-07"]
    cases=[
        (1,19,59,None),(1,20,0,"2026-12-01"),(1,23,59,"2026-12-01"),
        (2,0,0,"2026-12-01"),(2,7,59,"2026-12-01"),(2,8,0,"2026-12-01"),(2,19,59,"2026-12-01"),
        (2,20,0,"2026-12-02"),(4,20,0,"2026-12-04"),
        (5,7,59,"2026-12-04"),(5,19,59,"2026-12-04"),(5,20,0,None),(7,7,0,None),(7,20,0,"2026-12-07")]
    for d,h,m,want in cases:
        assert session(datetime(2026,12,d,h,m,tzinfo=KST),days)==want
    assert session(datetime(2026,12,1,11,tzinfo=timezone.utc),days)=="2026-12-01"
    now=datetime(2026,12,2,1,tzinfo=KST)
    old=now-COOLDOWN
    for rows,want in [
        ([],1), ([(1,"PUBLICATION_PENDING",old)],2),
        ([(1,"PUBLICATION_PENDING",old+timedelta(seconds=1))],None),
        ([(1,"CLAIMED",None)],None), ([(1,"UNCERTAIN",old)],None),
        ([(1,"COMMITTED",old)],None), ([(1,"PUBLICATION_PENDING",old),(2,"PUBLICATION_PENDING",old)],None),
        ([(2,"PUBLICATION_PENDING",old)],None), ([(1,"PUBLICATION_PENDING",None)],None)]:
        assert retry_number(rows,now)==want
    assert scheduled_slot(datetime(2026,12,2,18,7,tzinfo=KST),"15 23 * * 1-5")
    assert not scheduled_slot(datetime(2026,12,2,18,7,tzinfo=KST),"15 21 * * 1-5")
    assert not scheduled_slot(datetime(2026,12,2,20,0,tzinfo=KST),"15 23 * * 1-5")
    assert not scheduled_slot(datetime(2026,12,2,8,14,tzinfo=KST),"15 23 * * 1-5")
    assert not scheduled_slot(datetime(2026,12,6,9,0,tzinfo=KST),"15 23 * * 1-5")
    assert one_off_allowed(datetime(2026,12,2,20,15,tzinfo=KST),ONE_OFF_DAY)
    assert not one_off_allowed(datetime(2026,12,2,20,14,tzinfo=KST),ONE_OFF_DAY)
    assert not one_off_allowed(datetime(2026,12,3,0,0,tzinfo=KST),ONE_OFF_DAY)
    assert not one_off_allowed(datetime(2026,12,3,20,15,tzinfo=KST),"2026-12-03")
    assert execute({})["status"]=="DISABLED"
    print("Synthetic time-window, delayed schedule, retry and activation cases passed; no remote IO")

if __name__=="__main__":
    main()
