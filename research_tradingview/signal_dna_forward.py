"""Frozen Signal DNA candidate comparison using future existing draft records.

No additional collection, DB writes, live signals, formal prospective claims.
The 2026 historical ablations informed these rules. Freeze before Dec 7.
Existing drafts are unanchored; a separately verified external timestamp,
calendar and inventory are still required for formal evidence.
"""
import argparse,json,os
from datetime import date,datetime
from research_energy_pro.cloud_runner import conn,identity,verify_snapshot,EXPECTED,KST,check_files
from research_energy_pro.manual_outcome import verify_draft,outcome
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.anchor_verifier import window
from research_energy_pro.comparison import metrics
from research_tradingview.signal_dna import strict_vote_rule

PROTOCOL="NOVA-SIGNAL-DNA-FORWARD-20261204-01"
START="20261207"
LANES=("atr","energy","pro","cmf_momentum","range_momentum","range_cmf")
DROPS={"cmf_momentum":"range","range_momentum":"cmf","range_cmf":"momentum20"}
MIN_PRO=30
MIN_DAYS=20
H=5
FEES=(30,60)

def choose(payload,digest,day,received):
    if day<START or day not in EXPECTED:raise ValueError("pre-freeze or unconfigured")
    start,end=window(day)
    if received.tzinfo is None or not start<=received<end:raise ValueError("late draft")
    s=verify_draft(payload,digest)
    if s["day"]!=day:raise ValueError("day")
    rows={r["code"]:r for r in payload["feature_rows"]}
    out={k:list(s[k]) for k in ("atr","energy","pro")}
    for lane,drop in DROPS.items():
        out[lane]=[c for c in s["atr"] if strict_vote_rule(rows[c],drop)]
        if not set(out[lane])<=set(s["pro"]):raise ValueError("strict subset")
    if any(len(v)>2 or len(v)!=len(set(v)) for v in out.values()):raise ValueError("cap")
    return out

def report(days,records,bars,as_of,missing_snapshots):
    result={}
    for fee in FEES:
        group={}
        for lane in LANES:
            daily=[[outcome(d,c,days,bars,H,fee) for c in records[d][lane]] for d in days if d in records]
            rows=[r for a in daily for r in a];m=metrics(rows);known=[r for r in rows if r["state"]=="KNOWN"]
            m["positive_known_pct"]=100*sum(r["net_pct"]>0 for r in known)/len(known) if known else None
            m["mature_signal_days"]=sum(any(x["state"]!="PENDING" for x in a) for a in daily)
            m["sample_floor_met"]=m["mature"]>=MIN_PRO and m["mature_signal_days"]>=MIN_DAYS and m["unknown_pct"] is not None and m["unknown_pct"]<=5
            group[lane]=m
        result[str(fee)]=group
    return dict(status="FUTURE_DRAFT_DIAGNOSTIC_ONLY",protocol=PROTOCOL,as_of=as_of,start=START,
        configured_through=EXPECTED[-1],expected_sessions=len(days),recorded_sessions=len(records),
        missing_draft_sessions=[d for d in days if d not in records],missing_snapshot_sessions=missing_snapshots,
        metrics=result,formal_validation_ready=False,prospective_receipt=False,live_adoption=False,orders_enabled=False,
        note="Source draft DB timestamp window checked but not external timestamp. No formal claim. Configured calendar ends in Dec 2026 and must be extended with verified official sessions before sufficient sample is possible. Do not tune after observing future results.")

def run(dsn,as_of):
    if as_of not in EXPECTED or date.fromisoformat(as_of)>=datetime.now(KST).date():raise ValueError("completed configured session")
    if as_of<START:return report([],{}, {},as_of,[])
    days=[d for d in EXPECTED if START<=d<=as_of]
    check_files()
    records={};stocks={};missing=[]
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        for d,body,digest,received in c.execute("SELECT day,payload,sha256,received_at FROM nova_energy_pro_draft.daily_draft WHERE day >= %s AND day <= %s ORDER BY day",(date.fromisoformat(START),date.fromisoformat(as_of))).fetchall():
            day=d.strftime("%Y%m%d")
            if day not in days or day in records:raise ValueError("draft calendar")
            records[day]=choose(json.loads(body),digest,day,received)
        if records:
            for day in days:
                iso=date.fromisoformat(day)
                m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
                if not m:
                    missing.append(day);stocks[day]=[];continue
                s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
                i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
                stocks[day],_=verify_snapshot(day,m[0],s,i)
    codes={c for s in records.values() for v in s.values() for c in v}
    bars=bar_map(stocks,days,codes) if records else {}
    return report(days,records,bars,as_of,missing)

def self_test():
    from datetime import timedelta
    from research_energy_pro.selector import draft_receipt
    d=START
    r=dict(day=d,code="000001",core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.05)
    receipt=draft_receipt(d,[r],"a"*64)
    start,end=window(d)
    a=choose(receipt["payload"],receipt["sha256"],d,start+timedelta(minutes=1))
    assert a["pro"]==a["range_cmf"]==["000001"]
    assert a["range_momentum"]==a["cmf_momentum"]==[]
    for time in (start-timedelta(seconds=1),end):
        try:choose(receipt["payload"],receipt["sha256"],d,time)
        except ValueError:pass
        else:raise AssertionError("late/early")
    days=[x for x in EXPECTED if x>=d][:6]
    z=report(days,{d:a},{},days[-1],days)
    assert z["metrics"]["60"]["pro"]["unknown"]==1 and not z["metrics"]["60"]["pro"]["sample_floor_met"]
    assert z["missing_draft_sessions"]==days[1:] and not z["formal_validation_ready"]
    z=report(days[:2],{d:a},{},days[1],[])
    assert z["metrics"]["60"]["pro"]["pending"]==1
    assert not report([],{},{},"20261203",[])["recorded_sessions"]
    print("SIGNAL_DNA_FORWARD_FREEZE_SUBSET_WINDOW_PENDING_UNKNOWN_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--as-of");a=p.parse_args()
    if a.self_test:self_test()
    else:
        day=a.as_of or max(d for d in EXPECTED if date.fromisoformat(d)<datetime.now(KST).date())
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"],day),allow_nan=False))
        except Exception as e:
            print("SIGNAL_DNA_FORWARD_BLOCKED:",type(e).__name__)
            raise SystemExit(1) from None
