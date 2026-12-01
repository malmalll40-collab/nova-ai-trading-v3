"""Read-only exploratory market regime / matched 5-Core research comparison.

This is a reconstruction from verified stored daily inputs, NOT an original
observation-time market context, live 5-Core ranking, or prospective evidence.
"""
import argparse
import json
import os
from datetime import date, datetime
import pandas as pd
from regime_research import classify_benchmark
from research_energy_pro.cloud_runner import (
    conn, identity, checked_calendar, verify_snapshot, EXPECTED, KST)
from research_energy_pro.manual_outcome import verify_draft, evaluate, outcome
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.comparison import metrics, checked_rows, compare, HORIZONS, FEES

from research_energy_pro.overlap import overlap
from research_energy_pro.adaptive import replay as adaptive_replay
from research_energy_pro.readiness import audit as readiness_audit

LANES=("five_core_matched","atr","energy","pro","exploratory_pair")
REGIMES=("UP","DOWN","SIDEWAYS","UNKNOWN")
VOLATILITY=("HIGH","NORMAL","UNKNOWN")
MARKETS=("KOSPI","KOSDAQ","UNKNOWN")

def baseline(payload):
    # Same eligible population, global median-turnover ranking and two slots.
    # Remove only ATR ceiling and ENERGY/PRO refinements; no substitute if empty.
    pool=sorted(payload["feature_rows"],key=lambda r:(-r["turnover_log"],r["code"]))[:300]
    return [r["code"] for r in pool if r["core"]][:2]

def contexts(index, calendar, day):
    if day not in calendar:
        raise ValueError("context day")
    prior=calendar[:calendar.index(day)]
    result={}
    for market,ticker in (("KOSPI","^KS11"),("KOSDAQ","^KQ11")):
        a=index[(index.market==market)&(index.day<day)].sort_values("day")
        if list(a.day)!=prior:
            raise ValueError("index continuity")
        frame=pd.DataFrame({"Close":a.close.astype(float).to_numpy()},index=pd.to_datetime(a.day,format="%Y%m%d"))
        # The simulated cutoff is the signal date, so strictly previous session.
        c=classify_benchmark(frame,datetime.combine(date.fromisoformat(day),datetime.min.time(),tzinfo=KST),ticker)
        result[market]=(c["trend"],c["volatility"]) if c["status"]=="READY" else ("UNKNOWN","UNKNOWN")
    return result

def empty(as_of):
    days=EXPECTED[1:EXPECTED.index(as_of)+1]
    report=dict(status="NO_DRAFTS",draft_count=0,prospective_receipt=False,orders_enabled=False)
    return assemble(report,days,as_of,{},{})

def assemble(report,days,as_of,base,labels,market_contexts=None):
    out=compare(report,days,as_of)
    out["readiness_audit"]=readiness_audit(out)
    out["signal_overlap"]=overlap(report,days,base)
    out["adaptive_replay"]=adaptive_replay(report,days,base,market_contexts or {})
    out["context_kind"]="RECONSTRUCTED_PRIOR_SESSION_INDEX_NOT_ORIGINAL_OBSERVATION"
    out["baseline_kind"]="MATCHED_RESEARCH_5CORE_TOP300_TOP2_NOT_LIVE_RANKING"
    out["segments"]={}
    out["matched_five_core"]={}
    out["segment_warning"]="Descriptive only; small samples and correlated outcomes; not a model selection or live adoption."
    rs=report.get("results",[])
    for h in HORIZONS:
        mature_days=set(days[:-h])
        for fee in FEES:
            k=f"{h}d_{fee}bps"
            buckets={}
            all_rows={lane:[] for lane in LANES}
            for r in rs:
                d=r["day"]
                for lane in LANES:
                    if lane=="five_core_matched":
                        rr={"strategies":{lane:base[d]}}
                    else:rr=r
                    rows=checked_rows(rr,lane,h,fee,d in mature_days)
                    all_rows[lane].extend(rows)
                    for x in rows:
                        market,trend,vol=labels.get((d,x["code"]),("UNKNOWN","UNKNOWN","UNKNOWN"))
                        if market not in MARKETS or trend not in REGIMES or vol not in VOLATILITY:
                            raise ValueError("segment")
                        key=(market,trend,vol,lane)
                        buckets.setdefault(key,[]).append((d,x))
            out["matched_five_core"][k]={lane:metrics(rows) for lane,rows in all_rows.items()}
            core=out["matched_five_core"][k]["five_core_matched"]
            pro=out["matched_five_core"][k]["pro"]
            out["matched_five_core"][k]["pro_minus_core_precision_pp"]=None if core["precision_pct"] is None or pro["precision_pct"] is None else pro["precision_pct"]-core["precision_pct"]
            seg=[]
            for (market,trend,vol,lane),pairs in sorted(buckets.items()):
                m=metrics([x for _,x in pairs])
                n_days=len({d for d,x in pairs if x["state"]!="PENDING"})
                seg.append(dict(market=market,trend=trend,volatility=vol,strategy=lane,mature_signal_days=n_days,
                                sample_status="DESCRIPTIVE_ONLY" if m["mature"]>=30 and n_days>=12 else "INSUFFICIENT",**m))
            out["segments"][k]=seg
    return out

def run_context(dsn,as_of):
    if as_of not in EXPECTED[1:] or date.fromisoformat(as_of)>=datetime.now(KST).date():
        raise ValueError("explicit completed session required")
    days=EXPECTED[1:EXPECTED.index(as_of)+1]
    with conn(dsn,"nova_research") as c:
        identity(c,"nova_research")
        drafts=c.execute("SELECT day,payload,sha256 FROM nova_energy_pro_draft.daily_draft WHERE day<=%s ORDER BY day",(date.fromisoformat(as_of).isoformat(),)).fetchall()
        if not drafts:return empty(as_of)
        parsed=[];codes=set()
        for d,body,digest in drafts:
            payload=json.loads(body);sel=verify_draft(payload,digest)
            if sel["day"]!=d.strftime("%Y%m%d") or sel["day"] not in days:
                raise ValueError("draft day")
            b=baseline(payload)
            codes.update(sel["atr"]);codes.update(b)
            parsed.append((payload,digest,b))
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        ix,calendar=checked_calendar(seed,as_of)
        stocks={};stage_index=[]
        for d in calendar:
            if d<="20261125":continue
            iso=date.fromisoformat(d).isoformat()
            m=c.execute("SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s",(iso,)).fetchone()
            if not m:raise ValueError("missing expected snapshot")
            s=c.execute("SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code",(iso,)).fetchall()
            i=c.execute("SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market",(iso,)).fetchall()
            a,b=verify_snapshot(d,m[0],s,i)
            stocks[d]=a;stage_index.extend(b)
    index=pd.concat([ix,pd.DataFrame(stage_index)],ignore_index=True)
    if index.duplicated(["day","market"]).any():raise ValueError("duplicate index")
    bars=bar_map(stocks,days,codes)
    results=[];base={};labels={};market_contexts={}
    for payload,digest,selected in parsed:
        d=payload["selection"]["day"]
        ctx=contexts(index,calendar,d)
        market_contexts[d]=ctx
        markets={r["ISU_CD"]:r["market"] for r in stocks[d]}
        for code in set(payload["selection"]["atr"])|set(selected):
            market=markets.get(code,"UNKNOWN")
            trend,vol=ctx.get(market,("UNKNOWN","UNKNOWN"))
            labels[d,code]=(market,trend,vol)
        results.append(evaluate(payload,digest,days,bars))
        base[d]=[dict(code=code,horizon=h,fee_bps_per_side=fee,**outcome(d,code,days,bars,h,fee))
                 for code in selected for h in HORIZONS for fee in FEES]
    report=dict(status="EXPLORATORY_UNANCHORED_ONLY",draft_count=len(results),results=results,
                prospective_receipt=False,orders_enabled=False)
    return assemble(report,days,as_of,base,labels,market_contexts)

def self_test():
    from datetime import timedelta
    from research_energy_pro.selector import draft_receipt
    day="20261201"
    def feature(code,turn,atr,core=True):
        return dict(day=day,code=code,core=core,turnover_log=turn,atr_pct=atr,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.2)
    d=draft_receipt(day,[feature("000001",12,.05),feature("000002",11,.03),feature("000003",10,.03),feature("000004",13,.03,False)],"a"*64)
    assert baseline(d["payload"])==["000001","000002"]
    assert d["payload"]["selection"]["atr"]==["000002","000003"]
    prior=[(date.fromisoformat(day)-timedelta(days=61-i)).strftime("%Y%m%d") for i in range(61)]
    cal=prior+[day]
    index=pd.DataFrame([dict(day=x,market=m,close=(100+i if m=="KOSPI" else 200-i)) for m in ("KOSPI","KOSDAQ") for i,x in enumerate(cal)])
    c=contexts(index,cal,day)
    assert c["KOSPI"][0]=="UP" and c["KOSDAQ"][0]=="DOWN"
    index.loc[index.day==day,"close"]=999999
    assert contexts(index,cal,day)==c
    assert empty(day)["matched_five_core"]["5d_60bps"]["five_core_matched"]["precision_pct"] is None
    assert empty(day)["segments"]["5d_60bps"]==[]
    days=EXPECTED[1:8]
    x=dict(code="000001",horizon=5,fee_bps_per_side=60,state="KNOWN",clean=True,adverse=False,net_pct=4.,mae_pct=-1.,mfe_pct=5.)
    r=dict(day=day,prospective_receipt=False,orders_enabled=False,strategies=dict(atr=[],energy=[],pro=[],exploratory_pair=[]))
    rep=dict(status="EXPLORATORY_UNANCHORED_ONLY",draft_count=1,results=[r],prospective_receipt=False,orders_enabled=False)
    o=assemble(rep,days,days[-1],{day:[x]},{(day,"000001"):("KOSPI","UP","NORMAL")})
    assert o["segments"]["5d_60bps"][0]["precision_pct"]==100
    assert o["segments"]["5d_60bps"][0]["sample_status"]=="INSUFFICIENT"
    assert o["matched_five_core"]["5d_60bps"]["pro_minus_core_precision_pp"] is None
    assert o["strategy_adoption"]=="HOLD" and not o["formal_validation_ready"]
    print("CONTEXTUAL_COMPARISON_SYNTHETIC_OK; no live evidence")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--as-of");p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:self_test();return
    if a.as_of not in EXPECTED[1:]:p.error("explicit configured session YYYYMMDD")
    try:print(json.dumps(run_context(os.environ["NOVA_VOLUME_RESEARCH_DSN"],a.as_of),allow_nan=False))
    except Exception as e:print("CONTEXTUAL_COMPARISON_BLOCKED:",type(e).__name__);raise SystemExit(1) from None

if __name__=="__main__":main()
