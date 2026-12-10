"""Post-review hypotheses: confirmation, retest, and union comparisons.
Research only. Same cost and opportunity universe as V2; no live signals.
"""
import argparse,json,os
import numpy as np
import pandas as pd
import nova_regime_reversal_v2 as v2
from nova_evolution_forward_contract import digest
from nova_paper_cloud_ledger import require
from nova_signal_evolution_batch import features

RULES=("down_reclaim_control","down_failed_break","down_confirmed_break",
       "down_union","side_release_control","side_retest","side_support_reclaim",
       "side_union")
TARGETS={r:("D" if r.startswith("down_") else "S") for r in RULES}
POLICY=dict(v2.POLICY,version="RRE_V3_CONFIRMATION_RETEST",rules=list(RULES),
            target_regimes=TARGETS,confirmation_lookback=3,retest_lookback=5,
            retest_atr=.5,confirmation_volume_ratio=.9,retest_volume_ratio=.85,
            historical_reuse=True,independent_holdout=False)

def masks(g,idx):
    old,state,safe=v2.masks(g,idx)
    _,_,atr,_=features(g,idx)
    c,o,h,l,v=(g[k].astype(float) for k in ("close","open","high","low","vol"))
    p=c.shift();prior=g.day.map(idx).shift()
    rs5=(c/c.shift(5)-1)-(prior/prior.shift(5)-1)
    vr=v/v.shift().rolling(20).mean()
    # At most three prior sessions, no future confirmation backdating.
    setup=old.down_failed_break
    trigger=h.where(setup).shift().rolling(3,min_periods=1).max()
    floor=l.where(setup).shift().rolling(3,min_periods=1).min()
    confirmed=trigger.notna()&(c>trigger)&(l>floor)&(c>o)&(rs5>0)&(vr>=.9)
    # Retest a prior side-release level; only past releases can establish it.
    level=h.shift().rolling(10).max().where(old.side_release_control).shift()
    level=level.ffill(limit=4)
    retest=level.notna()&(p>=level)&(l<=level+.5*atr)&(l>=level-.5*atr)&(c>=level)&(c>p)&(rs5>0)&(vr>=.85)
    bottom=l.shift().rolling(20).min();top=h.shift().rolling(20).max()
    location=(c-l)/(h-l).replace(0,np.nan)
    support=(l<=bottom+.5*atr)&(l>=bottom-.5*atr)&(c>=bottom+.5*atr)&(c>o)&(c>p)&(location>=.7)&(c<top)&(rs5>0)&(vr>=.85)
    out=pd.DataFrame(dict(down_reclaim_control=old.down_reclaim_control,
        down_failed_break=old.down_failed_break,down_confirmed_break=confirmed,
        side_release_control=old.side_release_control,side_retest=retest,
        side_support_reclaim=support),index=g.index)
    out["down_union"]=out.down_reclaim_control|out.down_failed_break|out.down_confirmed_break
    out["side_union"]=out.side_release_control|out.side_retest|out.side_support_reclaim
    for rule in RULES:out[rule]=out[rule].fillna(False)&safe&state.eq(TARGETS[rule])
    return out[list(RULES)],state,safe

def evaluate(frames,idx,days,*,chosen=None):
    from nova_rre_outcome_audit import OutcomeAudit
    from nova_rre_exit_audit import ExitAudit
    from nova_rre_dynamic_exit_audit import DynamicExitAudit
    from nova_rre_prior_context_audit import PriorContextAudit
    audit=OutcomeAudit();exits=ExitAudit();dynamic=DynamicExitAudit();context=PriorContextAudit()
    def observe(*args):
        audit.observe(*args);exits.observe(*args);dynamic.observe(*args);context.observe(*args)
    result=v2.compare(frames,idx,days,chosen=chosen,mask_fn=masks,rules=RULES,targets=TARGETS,policy=POLICY,observer=observe)
    result['outcome_audit']=audit.report(result['results'])
    result['exit_audit']=exits.report(result['results'])
    result['dynamic_exit_audit']=dynamic.report(result['results'])
    result['prior_context_audit']=context.report(result['results'])
    return result

def evaluate_both(frames,idx,days,*,chosen=None):
    return dict(v2=v2.evaluate(frames,idx,days,chosen=chosen),v3=evaluate(frames,idx,days,chosen=chosen))

def annual(root):
    # Independently pinned 2016–2023 archives, distinct first-session panel.
    # No claim of uniform 10-year panel or independent exchange calendar.
    import nova_rebound_annual_archive as old
    days,index,frames,counts=old.load(root,panel_size=100)
    idx={m:dict(zip(q.day,q.close)) for m,q in index.groupby("market")}
    policy=dict(POLICY,panel="ANNUAL_FIXED_100_PER_MARKET")
    result=v2.compare(frames,idx,days,mask_fn=masks,rules=RULES,targets=TARGETS,
        policy=policy,calendar_cap=2500)
    result.update(annual_source_pins=old.PINS,raw_counts=counts,separate_recent_cohort=True,
                  independent_calendar_verified=False,adjusted_prices_verified=False)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--annual-root")
    args=parser.parse_args()
    try:
        if args.annual_root:
            result=annual(args.annual_root)
        else:
            dsn=os.getenv("NOVA_ATR_SOURCE_READ_DSN","")
            require(bool(dsn),"SOURCE_CONFIGURATION")
            result=v2.v1.run(dsn,extra_evaluator=evaluate_both)
        print(json.dumps(result,allow_nan=False),flush=True)
    except Exception as exc:
        print(json.dumps(dict(state="RESEARCH_BLOCKED",error_type=type(exc).__name__,
            signal_authorized=False,orders_enabled=False)),flush=True)
        raise SystemExit(1) from None
