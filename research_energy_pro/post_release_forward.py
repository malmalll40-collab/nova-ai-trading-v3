"""Separate post-publication observational protocol; never a live signal or formal receipt.

Freeze before first decision, Dec 8. Feature cutoff is the prior session.
Commit during decision day 12:00-14:00 KST; simulated entry is the NEXT
session open, never the already-passed decision-day opening price.
"""
import argparse,json,os
from datetime import date,datetime,time
from research_energy_pro.cloud_runner import KST,EXPECTED,conn,identity,source,check_files,analysis_publication,coverage_report,StageCoverageError,verify_snapshot
from research_energy_pro.selector import canonical,draft_receipt
from research_energy_pro.manual_outcome import verify_draft,outcome
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.comparison import metrics
from research_tradingview.signal_dna_forward import DROPS,LANES
from research_tradingview.signal_dna import strict_vote_rule
from research_energy_pro.signal_explanation import explain,PATTERNS,MIN_SIGNALS,MIN_DAYS
import hashlib

PROTOCOL="NOVA-POST-RELEASE-FORWARD-20261204-01"
START="20261208"
TABLE="nova_energy_pro_draft.post_release_v1"
H=5
FEES=(30,60)

def plan(now):
    if now.tzinfo is None:raise ValueError("timezone")
    now=now.astimezone(KST)
    d=now.strftime("%Y%m%d")
    if d<START or d not in EXPECTED[1:-1] or not time(12)<=now.time()<time(14):return None
    i=EXPECTED.index(d)
    return dict(feature_day=EXPECTED[i-1],decision_day=d,entry_day=EXPECTED[i+1])

def build_receipt(p,rows,source_digest):
    draft=draft_receipt(p["feature_day"],rows,source_digest)
    s=verify_draft(draft["payload"],draft["sha256"])
    feature={r["code"]:r for r in draft["payload"]["feature_rows"]}
    lanes={k:list(s[k]) for k in ("atr","energy","pro")}
    for lane,drop in DROPS.items():
        lanes[lane]=[c for c in s["atr"] if strict_vote_rule(feature[c],drop)]
        if not set(lanes[lane])<=set(s["pro"]):raise ValueError("strict subset")
    body=dict(protocol=PROTOCOL,**p,draft=draft,lanes=lanes,
              prospective_receipt=False,orders_enabled=False)
    return body,hashlib.sha256(canonical(body).encode()).hexdigest()

def verify_record(body,digest,received):
    p=plan(received)
    if p is None or any(body.get(k)!=v for k,v in p.items()):raise ValueError("receipt time")
    draft=body["draft"]
    verify_draft(draft["payload"],draft["sha256"])
    rebuilt,h=build_receipt(p,draft["payload"]["feature_rows"],draft["payload"]["source_sha256"])
    if rebuilt!=body or h!=digest:raise ValueError("receipt digest")

def append(dsn,p,body,digest):
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research",False)
        now=c.execute("SELECT clock_timestamp()").fetchone()[0]
        if plan(now)!=p:raise ValueError("expired")
        verify_record(body,digest,now)
        day=date.fromisoformat(p["decision_day"])
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(PROTOCOL+":"+p["decision_day"],))
        old=c.execute(f"SELECT payload,sha256,received_at FROM {TABLE} WHERE decision_day=%s",(day,)).fetchone()
        if old is None:
            c.execute(f"INSERT INTO {TABLE}(decision_day,payload,sha256) VALUES(%s,%s,%s)",(day,canonical(body),digest))
            old=c.execute(f"SELECT payload,sha256,received_at FROM {TABLE} WHERE decision_day=%s",(day,)).fetchone()
        if old is None or old[:2]!=(canonical(body),digest):raise ValueError("immutable conflict")
        verify_record(json.loads(old[0]),old[1],old[2])
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        r=c.execute(f"SELECT payload,sha256,received_at FROM {TABLE} WHERE decision_day=%s",(day,)).fetchone()
        if r is None or r[1]!=digest:raise ValueError("readback")
        verify_record(json.loads(r[0]),r[1],r[2])
    return dict(status="POST_RELEASE_OBSERVATION_RECORDED",**p,sha256=digest,prospective_receipt=False,orders_enabled=False)

def record(dsn):
    p=plan(datetime.now(KST))
    if p is None:return dict(status="OUTSIDE_OBSERVATION_WINDOW",orders_enabled=False)
    check_files()
    rows,h=source(dsn,p["feature_day"])
    return append(dsn,p,*build_receipt(p,rows,h))

def pattern_report(records,days,bars,fee):
    # Derive only from the previously verified, immutable receipt.
    groups={k:[] for k in PATTERNS}
    base=[]
    for d,p in sorted(records.items()):
        feature={r["code"]:r for r in p["draft"]["payload"]["feature_rows"]}
        for c in p["lanes"]["pro"]:
            k=explain(feature[c])["pattern"]
            r=observed_outcome(p,c,days,bars,fee)
            groups[k].append((d,r));base.append(r)
    out={}
    for k,rs in groups.items():
        m=metrics([r for _,r in rs])
        nd=len({d for d,r in rs if r["state"]!="PENDING"})
        enough=m["mature"]>=MIN_SIGNALS and nd>=MIN_DAYS and m["unknown_pct"]<=5
        out[k]=dict(m,mature_signal_days=nd,sample_floor_met=enough,
            evidence_status="DESCRIPTIVE_OBSERVATION" if enough else "INSUFFICIENT")
    for k in ("selected","known","unknown","pending","clean","adverse_conservative"):
        if sum(r[k] for r in out.values())!=metrics(base)[k]:raise ValueError("pattern parity")
    return dict(patterns=out,baseline=metrics(base),decision_changed=False,
        stock_probability_available=False,formal_validation_ready=False)

def report(dsn):
    check_files()
    eligible,deferred=analysis_publication(datetime.now(KST))
    cutoff=eligible[-1] if eligible else None
    records={};stocks={};missing=[]
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        for day,body,h,received in c.execute(f"SELECT decision_day,payload,sha256,received_at FROM {TABLE} ORDER BY decision_day").fetchall():
            p=json.loads(body);verify_record(p,h,received)
            d=day.strftime("%Y%m%d")
            if d!=p["decision_day"] or d in records:raise ValueError("record identity")
            records[d]=p
        if records and cutoff:
            first=min(p["feature_day"] for p in records.values())
            for d in [x for x in eligible if x>=first]:
                iso=date.fromisoformat(d)
                m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
                if not m:missing.append(d);stocks[d]=[];continue
                s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
                i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
                stocks[d],_=verify_snapshot(d,m[0],s,i)
    days=list(stocks)
    codes={c for p in records.values() for a in p["lanes"].values() for c in a}
    bars=bar_map(stocks,days,codes) if days else {}
    out={}
    for fee in FEES:
        out[str(fee)]={}
        for lane in LANES:
            daily=[(d,[observed_outcome(p,c,days,bars,fee) for c in p["lanes"][lane]]) for d,p in sorted(records.items())]
            m=metrics([r for _,rs in daily for r in rs])
            m["mature_signal_days"]=sum(any(r["state"]!="PENDING" for r in rs) for _,rs in daily)
            out[str(fee)][lane]=m
    now=datetime.now(KST)
    due=[d for d in EXPECTED[1:-1] if START<=d and (d<now.strftime("%Y%m%d") or d==now.strftime("%Y%m%d") and now.time()>=time(14))]
    return dict(status="OBSERVATION_DIAGNOSTIC_ONLY",protocol=PROTOCOL,analysis_cutoff=cutoff,not_yet_published_days=deferred,
        recorded_sessions=len(records),missing_observation_days=[d for d in due if d not in records],missing_snapshot_days=missing,
        configured_through=EXPECTED[-1],metrics=out,
        pro_pattern_diagnostics={str(fee):pattern_report(records,days,bars,fee) for fee in FEES},formal_validation_ready=False,prospective_receipt=False,orders_enabled=False,live_adoption=False)

def observed_outcome(p,code,days,bars,fee):
    d=p["decision_day"];f=p["feature_day"]
    if d not in days or days.index(d)+H>=len(days):return dict(state="PENDING")
    if days[days.index(d)+1]!=p["entry_day"]:raise ValueError("entry calendar")
    a,b=bars.get((f,code)),bars.get((d,code))
    if not a or not b or b["close"]-b["delta"]!=a["close"] or b["shares"]!=a["shares"]:return dict(state="UNKNOWN")
    return outcome(d,code,days,bars,H,fee)

def self_test():
    def at(d,h,m=0):return datetime(2026,12,d,h,m,tzinfo=KST)
    assert plan(at(7,12)) is None and plan(at(8,11,59)) is None and plan(at(8,14)) is None
    p=plan(at(8,12))
    assert p==dict(feature_day="20261207",decision_day="20261208",entry_day="20261209")
    assert plan(at(14,12))["feature_day"]=="20261211"
    r=dict(day=p["feature_day"],code="000001",core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    body,h=build_receipt(p,[r],"a"*64)
    verify_record(body,h,at(8,12,1))
    for t in (at(8,11,59),at(8,14),at(9,12)):
        try:verify_record(body,h,t)
        except ValueError:pass
        else:raise AssertionError("late or backdated record")
    ds=EXPECTED[EXPECTED.index(p["feature_day"]):EXPECTED.index(p["decision_day"])+H+1]
    bars={(d,"000001"):dict(open=100,high=110,low=99,close=105,delta=0,shares=1000,volume=100) for d in ds}
    # Make the already-passed decision-day open very different, but keep
    # the synthetic bar internally valid. It must not become the entry.
    b=bars[(p["decision_day"],"000001")]
    b.update(open=80,low=79)
    got=observed_outcome(p,"000001",ds,bars,60)
    expected=100*(105/100*(1-.006)/(1+.006)-1)
    assert got["state"]=="KNOWN" and abs(got["net_pct"]-expected)<1e-9
    groups=pattern_report({p["decision_day"]:body},ds,bars,60)
    assert groups["patterns"]["range+cmf+momentum20"]["known"]==1
    assert groups["baseline"]["selected"]==1 and not groups["patterns"]["range+cmf+momentum20"]["sample_floor_met"]
    assert pattern_report({p["decision_day"]:body},ds[:-1],bars,60)["baseline"]["pending"]==1
    assert pattern_report({},[],{},60)["baseline"]["selected"]==0
    assert not groups["decision_changed"] and not groups["formal_validation_ready"]
    b["low"]=99
    assert observed_outcome(p,"000001",ds,bars,60)["state"]=="UNKNOWN"
    b["low"]=79
    assert observed_outcome(p,"000001",ds[:-1],bars,60)["state"]=="PENDING"
    bars.pop((p["feature_day"],"000001"))
    assert observed_outcome(p,"000001",ds,bars,60)["state"]=="UNKNOWN"
    print("POST_RELEASE_WINDOW_FREEZE_NEXT_OPEN_OK")

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--mode",choices=("test","report","record"),default="test");m=a.parse_args().mode
    if m=="test":self_test()
    else:
        try:print(json.dumps((report if m=="report" else record)(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except StageCoverageError as e:print(json.dumps(e.report));raise SystemExit(1) from None
        except Exception as e:print("POST_RELEASE_BLOCKED:",type(e).__name__);raise SystemExit(1) from None
