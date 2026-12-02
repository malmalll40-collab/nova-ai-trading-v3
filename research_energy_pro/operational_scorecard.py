"""Read-only session coverage, verified snapshot integrity and draft timing.
Does not certify the provisional calendar, inventory, source rights or receipts.
"""
import argparse,json,os
from datetime import date,datetime,timedelta
from research_energy_pro.cloud_runner import EXPECTED,KST,conn,identity,verify_snapshot,check_files
from research_energy_pro.manual_outcome import verify_draft

def deadline(day):
    return datetime.combine(date.fromisoformat(day)+timedelta(days=1),datetime.min.time(),tzinfo=KST).replace(hour=8)

def assemble(now,days,snapshots,drafts):
    if now.tzinfo is None or days!=sorted(set(days)):raise ValueError("clock/calendar")
    now=now.astimezone(KST)
    rows=[]
    for day in days:
        end=deadline(day)
        if now<end-timedelta(hours=12):continue
        s=snapshots.get(day);d=drafts.get(day)
        if s and (s["received_at"].tzinfo is None or s["received_at"]>now):raise ValueError("snapshot clock")
        if d and (d["received_at"].tzinfo is None or d["received_at"]>now):raise ValueError("draft clock")
        if s is None:source="MISSING" if now>=end else "AWAITING_PUBLICATION"
        else:source="BEFORE_DRAFT_DEADLINE" if s["received_at"]<end else "LATE_HISTORICAL_ONLY"
        if d is None:receipt="MISSED" if now>=end else "WINDOW_NOT_CLOSED"
        else:
            received=d["received_at"]
            receipt="UNANCHORED_DRAFT" if end-timedelta(hours=2)<=received<end else "OUTSIDE_DRAFT_WINDOW"
            if s is None or received<s["received_at"]:receipt="SOURCE_TIME_INCONSISTENT"
        rows.append(dict(day=day,source=source,stock_rows=s["stock_rows"] if s else 0,index_rows=s["index_rows"] if s else 0,
                         inventory_verified=s["inventory_verified"] if s else False,draft=receipt,
                         draft_signal_count=d["signal_count"] if d else None,formal_receipt=False))
    return dict(status="READ_ONLY_OPERATIONAL_SCORECARD",as_of=now.isoformat(),sessions=rows,
                snapshots=sum(x["stock_rows"]>0 for x in rows),late_historical_sessions=sum(x["source"]=="LATE_HISTORICAL_ONLY" for x in rows),
                missed_draft_sessions=sum(x["draft"]=="MISSED" for x in rows),formal_receipts=0,formal_required_sessions=250,
                calendar_verified=False,source_rights_verified=False,formal_validation_ready=False,orders_enabled=False,
                note="Provisional reviewed December calendar only; hash checks are not independent inventory or external timestamp proof.")

def run(dsn):
    check_files()
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        now=c.execute("SELECT clock_timestamp()").fetchone()[0]
        ss={};ds={}
        for day in EXPECTED:
            if now<deadline(day)-timedelta(hours=12):continue
            iso=date.fromisoformat(day).isoformat()
            m=c.execute("SELECT digest,received_at,inventory_verified FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
            if m:
                s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
                i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
                a,b=verify_snapshot(day,m[0],s,i)
                ss[day]=dict(received_at=m[1],inventory_verified=m[2] is True,stock_rows=len(a),index_rows=len(b))
            if day=="20261130":continue
            d=c.execute("SELECT payload,sha256,received_at FROM nova_energy_pro_draft.daily_draft WHERE day=%s",(iso,)).fetchone()
            if d:
                sel=verify_draft(json.loads(d[0]),d[1])
                if sel["day"]!=day:raise ValueError("draft day")
                ds[day]=dict(received_at=d[2],signal_count=len(sel["pro"]))
    out=assemble(now,EXPECTED[1:],ss,ds)
    out["warmup_nov30_verified"]="20261130" in ss
    return out

def self_test():
    days=["20261201","20261202","20261203"]
    end=deadline(days[0]);now=end+timedelta(days=1,hours=1)
    def snap(t):return dict(received_at=t,stock_rows=2771,index_rows=2,inventory_verified=False)
    s={days[0]:snap(end+timedelta(hours=1)),days[1]:snap(end+timedelta(hours=20))}
    d={days[1]:dict(received_at=end+timedelta(hours=23),signal_count=0)}
    x=assemble(now,days,s,d)
    assert x["sessions"][0]["source"]=="LATE_HISTORICAL_ONLY" and x["sessions"][0]["draft"]=="MISSED"
    assert x["sessions"][1]["draft"]=="UNANCHORED_DRAFT" and x["sessions"][1]["draft_signal_count"]==0
    assert x["formal_receipts"]==0 and not x["formal_validation_ready"]
    d[days[1]]["received_at"]=end+timedelta(hours=19)
    assert assemble(now,days,s,d)["sessions"][1]["draft"]=="SOURCE_TIME_INCONSISTENT"
    print("OPERATIONAL_SCORECARD_SYNTHETIC_OK")

def main():
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test();return
    try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
    except Exception as e:print("SCORECARD_BLOCKED:",type(e).__name__);raise SystemExit(1) from None
if __name__=="__main__":main()
