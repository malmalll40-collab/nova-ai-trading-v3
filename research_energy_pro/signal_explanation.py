"""Explain frozen PRO candidates without modifying their membership or rank.
Historical group evidence is descriptive, not a stock-specific probability.
All evidence is from strictly earlier completed fifth-session outcomes.
"""
import math
from collections import Counter
from research_energy_pro.selector import THRESHOLDS,select
from research_energy_pro.comparison import metrics
from research_energy_pro.regime_policy_v2 import wilson

H=5
MIN_SIGNALS=30
MIN_DAYS=20
VOTES=("range","cmf","momentum20")
PATTERNS=("range+cmf","range+momentum20","cmf+momentum20","range+cmf+momentum20")

def explain(row):
    if row["core"] is not True:raise ValueError("core")
    a,b,c=THRESHOLDS
    values=(row["range_ratio"],row["cmf_value"],row["ret20"])
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):raise ValueError("missing vote")
    votes=dict(zip(VOTES,(values[0]<a,values[1]>b,values[2]>c)))
    pattern="+".join(k for k,v in votes.items() if v)
    if not 0<row["atr_pct"]<=.04 or not row["compression"]<1 or not row["ret5"]>0 or pattern not in PATTERNS:raise ValueError("not PRO")
    return dict(pattern=pattern,vote_count=sum(votes.values()),votes=votes,
        requirements={"core":True,"atr_limit":True,"compression":True,"positive5":True},
        measurements={k:dict(value=v,threshold=t,operator=o) for k,v,t,o in zip(VOTES,values,THRESHOLDS,("<",">",">"))})

def evidence(items):
    if any(r["state"] not in ("KNOWN","UNKNOWN") for _,r in items):raise ValueError("future")
    m=metrics([r for _,r in items]);n=m["mature"];nd=len({d for d,_ in items})
    supported=n>=MIN_SIGNALS and nd>=MIN_DAYS and m["unknown_pct"]<=5
    return dict(signals=n,signal_days=nd,unknown=m["unknown"],status="DESCRIPTIVE_HISTORY" if supported else "INSUFFICIENT",
        clean_rate_pct=m["precision_pct"] if supported else None,
        adverse_rate_pct=m["adverse_pct"] if supported else None,
        mean_known_net_pct=m["known_mean_net_pct"] if supported else None,
        clean_lower_wilson_pct=100*wilson(m["clean"],n) if supported else None)

def trace(days,features,rows):
    if days!=sorted(set(days)) or set(rows)!=set(days) or set(features)!=set(days):raise ValueError("calendar")
    history={k:[] for k in PATTERNS};pool=[];out={}
    for i,d in enumerate(days):
        j=i-H-1
        if j>=0:
            old=days[j]
            for code,r in rows[old].items():
                k=explain(features[old][code])["pattern"]
                history[k].append((old,r));pool.append((old,r))
        if list(features[d])!=list(rows[d]) or len(rows[d])>2:raise ValueError("selection parity")
        out[d]={}
        for code,f in features[d].items():
            if f["day"]!=d or f["code"]!=code:raise ValueError("identity")
            e=explain(f)
            e.update(pattern_evidence=evidence(history[e["pattern"]]),pro_evidence=evidence(pool),
                decision_changed=False,stock_probability=None)
            out[d][code]=e
    return out

def report(days,top,selected,all_rows):
    features={d:{} for d in days};rows={d:{} for d in days}
    wanted={(d,c) for d in days for c in selected[d]["pro"]}
    source={}
    for r in top.to_dict("records"):
        key=(r["day"],r["code"])
        if key in wanted:
            if key in source:raise ValueError("duplicate feature")
            source[key]=r
    if set(source)!=wanted:raise ValueError("missing feature")
    for d in days:
        pro=[r for k,r in all_rows[d] if k=="pro"]
        by={r["code"]:r for r in pro}
        if len(by)!=len(pro) or len(selected[d]["pro"])!=len(by) or set(by)!=set(selected[d]["pro"]):raise ValueError("PRO membership")
        for c in selected[d]["pro"]:
            features[d][c]=source[(d,c)];rows[d][c]=by[c]
    t=trace(days,features,rows)
    phases={}
    early=[d for i,d in enumerate(days[:-H]) if days[i+H]<"20260101"]
    late=[d for d in days[:-H] if d>="20260101"]
    for name,ds in (("all",days[:-H]),("early_purged",early),("2026_reviewed",late)):
        groups={k:[] for k in PATTERNS};support=Counter();baseline=[]
        for d in ds:
            for c,r in rows[d].items():
                e=t[d][c];groups[e["pattern"]].append((d,r));baseline.append(r)
                support[e["pattern_evidence"]["status"]]+=1
        merged=[r for a in groups.values() for _,r in a]
        if metrics(merged)!=metrics(baseline):
            # Float sums can differ by accumulation order; compare counts exactly.
            for k in ("selected","known","unknown","clean","adverse_conservative"):
                if metrics(merged)[k]!=metrics(baseline)[k]:raise ValueError("partition parity")
        phases[name]=dict(sessions=len(ds),baseline=metrics(baseline),explained=len(merged),
            pattern_evidence_coverage=dict(support),
            patterns={k:dict(metrics([r for _,r in a]),signal_days=len({d for d,_ in a})) for k,a in groups.items()})
    return dict(status="PRO_EXPLANATION_RESEARCH_ONLY",phases=phases,
        decision_changed=False,stock_probability_available=False,independent_holdout=False,
        prospective_receipt=False,orders_enabled=False,
        note="Exact frozen vote explanations; no filtering or reranking. Historical pattern evidence shown only above fixed sample floor. No causal, calibrated or independent probability claim.")

def self_test():
    from datetime import date,timedelta
    ds=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(45)]
    fs={};rs={}
    for i,d in enumerate(ds):
        f=dict(day=d,code="000001",core=True,turnover_log=10.,atr_pct=.03,compression=.8,ret5=.01,range_ratio=.5,cmf_value=.2,ret20=.05)
        assert select(d,[f])["pro"]==["000001"]
        fs[d]={"000001":f}
        rs[d]={"000001":dict(code="000001",state="KNOWN",net_pct=4.,mae_pct=-1.,mfe_pct=6.,clean=True,adverse=False) if i+H<len(ds) else dict(code="000001",state="PENDING")}
    t=trace(ds,fs,rs)
    assert t[ds[34]]["000001"]["pattern_evidence"]["status"]=="INSUFFICIENT"
    a=t[ds[35]]["000001"]
    assert a["pattern"]=="range+cmf" and a["pattern_evidence"]["signals"]==30
    assert a["pattern_evidence"]["clean_rate_pct"]==100 and a["stock_probability"] is None
    changed={d:{c:dict(r,clean=False,adverse=True,net_pct=-9.) if i>=35 and r["state"]=="KNOWN" else r for c,r in rs[d].items()} for i,d in enumerate(ds)}
    assert trace(ds,fs,changed)[ds[35]]==t[ds[35]]
    for f in (dict(fs[ds[0]]["000001"],range_ratio=None),dict(fs[ds[0]]["000001"],compression=1.)):
        try:explain(f)
        except ValueError:pass
        else:raise AssertionError("invalid explanation")
    import pandas as pd
    z=report(ds,pd.DataFrame([f for a in fs.values() for f in a.values()]),
        {d:{"pro":["000001"]} for d in ds},{d:[("pro",r) for r in a.values()] for d,a in rs.items()})
    assert z["phases"]["all"]["explained"]==40
    assert z["phases"]["all"]["patterns"]["range+cmf"]["clean"]==40
    assert z["phases"]["all"]["pattern_evidence_coverage"]=={"INSUFFICIENT":35,"DESCRIPTIVE_HISTORY":5}
    assert z["decision_changed"] is False and z["stock_probability_available"] is False
    print("PRO_EXPLANATION_VOTE_PARITY_EMBARGO_AND_SUPPORT_OK")

if __name__=="__main__":self_test()
