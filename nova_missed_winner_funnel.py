"""Read-only opportunity funnel on verified historical completed-bar cohorts.
Not production ranking, actual published recommendations, or an adoption decision.
"""
import numpy as np
import pandas as pd

GATES=("market_gate","trend","strength_or_entry","risk")
H=5

def audit(q,depth=2):
    """One row per market/day/code, boolean gates, past-only rank_score.
    Future clean label True/False or null. No refill using future outcomes.
    """
    if type(depth) is not int or not 1<=depth<=60:raise ValueError("DEPTH")
    cols=["market","day","code","rank_score","clean",*GATES]
    if not set(cols)<=set(q) or q.duplicated(["market","day","code"]).any():raise ValueError("IDENTITY")
    if not q[list(GATES)].isin([True,False]).all().all():raise ValueError("GATES")
    if not np.isfinite(q.rank_score).all():raise ValueError("RANK")
    if not q.clean.dropna().isin([True,False]).all():raise ValueError("OUTCOME")
    z=q.copy()
    z["passes"]=z[list(GATES)].all(axis=1)
    z["selected"]=False
    ranked=z[z.passes].sort_values(["market","day","rank_score","code"],ascending=[True,True,False,True])
    # Index must be unique to mark the original rows unambiguously.
    if not z.index.is_unique:raise ValueError("INDEX")
    z.loc[ranked.groupby(["market","day"],sort=False).head(depth).index,"selected"]=True
    report=[]
    for group,g in [("all",z)]+list(z.groupby("market")):
        known=g.clean.notna();w=g.clean.eq(True);passed=g.passes;selected=g.selected
        fail=g.loc[w&~passed,list(GATES)].eq(False)
        d=dict(group=group,eligible=len(g),known=int(known.sum()),unknown=int((~known).sum()),
            clean=int(w.sum()),captured=int((w&selected).sum()),missed_rank=int((w&passed&~selected).sum()),
            missed_gate=int((w&~passed).sum()),selected=int(selected.sum()),selected_unknown=int((selected&~known).sum()),
            gate_failures={k:int(fail[k].sum()) for k in GATES},
            single_gate_failures={k:int((fail[k]&fail.sum(axis=1).eq(1)).sum()) for k in GATES},
            multiple_gate_failures=int(fail.sum(axis=1).gt(1).sum()))
        if d["clean"]!=d["captured"]+d["missed_rank"]+d["missed_gate"]:raise ValueError("FUNNEL")
        report.append(d)
    return dict(state="HISTORICAL_FUNNEL_ONLY",depth=depth,groups=report,signal_authorized=False,production_parity=False,independent_holdout=False)

def scan_diagnostic(result):
    """Interpret existing scan counters; no provider, cache, or policy mutation.
    Missing counters never guessed; timing cannot be inferred from hit counts.
    """
    names=("deep_target","deep_succeeded","deep_failed","deep_retry_attempts","deep_retry_recovered")
    if any(type(result.get(k)) is not int or result[k]<0 for k in names):raise ValueError("COUNTERS")
    t,s,f,a,r=(result[k] for k in names)
    if s+f>t or r>a:raise ValueError("COUNTER_SCOPE")
    cache=result.get("scan_cache_counts")
    if not isinstance(cache,dict) or set(cache)!={"HIT","MISS","BYPASS"} or any(type(v) is not int or v<0 for v in cache.values()):raise ValueError("CACHE")
    n=sum(cache.values())
    if n>s+f:raise ValueError("CACHE_SCOPE")
    return dict(target=t,completed=s+f,failed=f,unprocessed=t-s-f,retry_attempts=a,retry_recovered=r,cache_observed=n,cache_hit_pct=100*cache["HIT"]/n if n else None,cache_unclassified=s+f-n,latency_measured=False,provider_calls=0,production_changed=False)
