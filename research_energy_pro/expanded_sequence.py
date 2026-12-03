"""Expand sequence diagnostics to the frozen pre-cap ATR candidate cohort.
Not executable picks, not independent data, never used for current ranking.
"""
import argparse,json,os
from research_energy_pro.historical_replay import load,top_pools,selections,PARITY,CUTOFF
from research_energy_pro.feature_bridge import compute,index_inputs
from research_energy_pro.manual_neon_outcome import bar_map
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.vote_sequence import classify,votes,CATEGORIES,LOOKBACK,H,FEE
from research_energy_pro.comparison import metrics

GROUPS=CATEGORIES+("zero_or_one_vote",)

def label(history):
    if len(history)!=LOOKBACK+1 or any(r is None for r in history):return "incomplete"
    v=[votes(r) for r in history]
    if any(x is None for x in v):return "incomplete"
    return "zero_or_one_vote" if sum(v[-1])<2 else classify(history)

def paths(raw,ix,days,pool):
    seq={d:i for i,d in enumerate(days)}
    wanted=set(zip(pool.day,pool.code))
    keys={(days[j],c) for d,c in wanted for j in range(max(0,seq[d]-LOOKBACK),seq[d]+1)}
    codes={c for _,c in wanted};found={}
    idx,_=index_inputs(ix,days)
    for m in ("KOSPI","KOSDAQ"):
        r=raw[raw.market.eq(m)&raw.ISU_CD.isin(codes)]
        syms=sorted(r.ISU_CD.unique())
        for i in range(0,len(syms),100):
            q=compute(r[r.ISU_CD.isin(syms[i:i+100])],idx[idx.market.eq(m)],days)
            q=q[q.code.isin(codes)]
            for f in q.to_dict("records"):
                k=(f["day"],f["code"])
                if k in keys:
                    if k in found:raise ValueError("duplicate")
                    found[k]=(m,f)
    if not wanted<=set(found):raise ValueError("identity")
    for f in pool.to_dict("records"):
        if votes(f)!=votes(found[(f["day"],f["code"])][1]):raise ValueError("vote parity")
    out={}
    for d,c in wanted:
        i=seq[d];market=found[(d,c)][0]
        h=[found.get((days[j],c)) for j in range(max(0,i-LOOKBACK),i+1)]
        out[(d,c)]=label([x[1] if x and x[0]==market else None for x in h])
    return out

def describe(rows):
    m=metrics([o for d,c,k,o in rows]);nd=len({d for d,c,k,o in rows})
    return dict(m,signal_days=nd,unique_symbols=len({c for d,c,k,o in rows}),
        sample_floor_met=m["mature"]>=30 and nd>=20 and m["unknown_pct"]<=5)

def summarize(rows):
    if len({(d,c) for d,c,k,o in rows})!=len(rows) or any(k not in GROUPS or o["state"] not in ("KNOWN","UNKNOWN") for d,c,k,o in rows):raise ValueError("cohort")
    base=describe(rows);groups={k:describe([r for r in rows if r[2]==k]) for k in GROUPS}
    for k in ("selected","known","unknown","clean","adverse_conservative"):
        if sum(v[k] for v in groups.values())!=base[k]:raise ValueError("partition")
    return dict(baseline=base,groups=groups)

def run(dsn):
    raw,ix,days=load(dsn);top,eligible=top_pools(raw,ix,days);s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(x[k]) for x in s.values())
    if parity!=PARITY:raise ValueError("frozen parity")
    pool=top[top.core & top.atr_pct.le(.04)].copy()
    if len(pool)!=4288:raise ValueError("precap parity")
    labs=paths(raw,ix,days,pool)
    codes=set(pool.code)
    stocks={d:q.to_dict("records") for d,q in raw[raw.ISU_CD.isin(codes)].groupby("BAS_DD",sort=False)}
    bars=bar_map({d:stocks.get(d,[]) for d in days},days,codes)
    rows=[(d,c,labs[(d,c)],outcome(d,c,days,bars,H,FEE)) for d,c in sorted(labs) if d in set(days[144:-H])]
    early={d for i,d in enumerate(days[:-H]) if days[i+H]<"20260101"}
    late={d for d in days[:-H] if d>="20260101"}
    result={}
    for name,rs in (("all",rows),("early_purged",[r for r in rows if r[0] in early]),("2026_reviewed",[r for r in rows if r[0] in late])):
        atr=[r for r in rs if r[1] in s[r[0]]["atr"]];pro=[r for r in atr if r[1] in s[r[0]]["pro"]]
        result[name]={"precap":summarize(rs),"atr_top2":summarize(atr),"pro":summarize(pro),"atr_not_pro":summarize([r for r in atr if r[1] not in s[r[0]]["pro"]])}
    if result["all"]["pro"]["baseline"]["selected"]!=90 or result["all"]["atr_top2"]["baseline"]["selected"]!=493:raise ValueError("mature parity")
    if result["all"]["pro"]["groups"]["already_active"]["selected"]!=37:raise ValueError("sequence parity")
    return dict(status="EXPANDED_SEQUENCE_RESEARCH_ONLY",cutoff=CUTOFF,parity=parity,precap_candidates=len(pool),phases=result,horizon=H,fee_bps_per_side=FEE,orders_enabled=False,live_adoption=False,independent_holdout=False,prospective_receipt=False,
        note="Precap group is a diagnostic population, not tradable picks. Current streak onset only; missing rows are not false votes. Overlapping signals and already reviewed periods cannot establish independent edge. No new ranking, filter, threshold fit or individual probability.")

def self_test():
    from research_energy_pro.selector import THRESHOLDS
    a,b,c=THRESHOLDS
    def r(x,y,z):return dict(range_ratio=a-.01 if x else a+.01,cmf_value=b+.01 if y else b-.01,ret20=c+.01 if z else c-.01)
    off=r(0,0,0);on=r(1,1,1)
    assert label([off]*6)=="zero_or_one_vote"
    assert label([off]*5+[r(1,1,0)])=="two_votes_only"
    assert label([on]*6)=="already_active"
    assert label([None]+[on]*5)=="incomplete"
    assert label([off,r(1,0,0),r(1,1,0),on,on,on])=="range_first"
    o=dict(state="KNOWN",clean=True,adverse=False,net_pct=4.,mae_pct=-1.,mfe_pct=5.)
    rows=[("20260102","000001","range_first",o),("20260103","000002","zero_or_one_vote",dict(state="UNKNOWN"))]
    z=summarize(rows)
    assert z["baseline"]["selected"]==2 and z["groups"]["zero_or_one_vote"]["unknown"]==1
    assert summarize([])["baseline"]["selected"]==0
    try:summarize(rows+rows)
    except ValueError:pass
    else:raise AssertionError("duplicate")
    print("EXPANDED_SEQUENCE_COHORT_AND_PARTITION_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("EXPANDED_SEQUENCE_BLOCKED",type(e).__name__);raise SystemExit(1) from None
