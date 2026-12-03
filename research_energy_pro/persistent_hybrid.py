"""Fixed additive PRO+ATR persistence hypothesis; retrospective research only.
Keep every original PRO selection; add only persistent ATR top2 non-PRO.
All lanes use identical sessions and the frozen two-slot maximum.
"""
import argparse,json,os
from research_energy_pro.historical_replay import load,top_pools,selections,historical_rows,PARITY,CUTOFF
from research_energy_pro.expanded_sequence import paths
from research_energy_pro.manual_outcome import outcome
from research_energy_pro.adaptive import score,H,FEE

LANES=("atr","pro","pro_persistent_only","persistent_addition","pro_plus_persistent")

def choose(day,selected,labels):
    a,p=selected["atr"],selected["pro"]
    if len(a)>2 or len(set(a))!=len(a) or len(set(p))!=len(p) or not set(p)<=set(a):raise ValueError("membership")
    if any((day,c) not in labels for c in a):raise ValueError("missing label")
    keep=[c for c in p if labels[day,c]=="already_active"]
    add=[c for c in a if c not in p and labels[day,c]=="already_active"]
    union=list(p)+add
    if len(union)>2 or len(set(union))!=len(union):raise ValueError("cap")
    return dict(atr=list(a),pro=list(p),pro_persistent_only=keep,persistent_addition=add,pro_plus_persistent=union)

def evaluate(days,choices,outcomes):
    if days!=sorted(set(days)):raise ValueError("calendar")
    report={k:score([(d,[outcomes[d,c] for c in choices[d][k]]) for d in days]) for k in LANES}
    b,a,u=(report[k] for k in ("pro","persistent_addition","pro_plus_persistent"))
    for k in ("selected","known","unknown","clean","adverse_conservative"):
        if b[k]+a[k]!=u[k]:raise ValueError("union accounting")
    extra_days=sum(bool(choices[d]["persistent_addition"]) and not choices[d]["pro"] for d in days)
    delta={k:None if u[k] is None or b[k] is None else u[k]-b[k] for k in ("precision_pct","known_mean_net_pct","adverse_pct","slot_mean_unknown_zero_pct","slot_mean_unknown_minus100_pct","slot_adverse_pct")}
    return dict(lanes=report,delta_vs_pro=delta,additional_signal_days=extra_days,original_pro_preserved=True,
        added_clean=a["clean"],added_adverse=a["adverse_conservative"],added_unknown=a["unknown"])

def run(dsn):
    raw,ix,days=load(dsn);top,eligible=top_pools(raw,ix,days);s=selections(top,days)
    parity=dict(raw_rows=len(raw),sessions=len(days),eligible=eligible,top300=len(top))
    for k in ("atr","energy","pro","exploratory_pair","missing_pro_features"):parity[k]=sum(len(v[k]) for v in s.values())
    if parity!=PARITY:raise ValueError("frozen parity")
    wanted={(d,c) for d in days for c in s[d]["atr"]}
    pool=top[top.core & top.atr_pct.le(.04)].copy()
    if len(pool)!=4288:raise ValueError("precap parity")
    subset=pool[[ (d,c) in wanted for d,c in zip(pool.day,pool.code) ]]
    if len(subset)!=493 or set(zip(subset.day,subset.code))!=wanted:raise ValueError("ATR identity")
    labels=paths(raw,ix,days,subset)
    choices={d:choose(d,s[d],labels) for d in days}
    mature=days[144:-H]
    bars=historical_rows(raw,s,days)
    outcomes={(d,c):dict(code=c,horizon=H,fee_bps_per_side=FEE,**outcome(d,c,days,bars,H,FEE)) for d in mature for c in s[d]["atr"]}
    early={d for i,d in enumerate(days[:-H]) if days[i+H]<"20260101"}
    late={d for d in days[:-H] if d>="20260101"}
    periods={"all":mature,"early_purged":[d for d in mature if d in early],"2026_reviewed":[d for d in mature if d in late]}
    phases={k:evaluate(ds,choices,outcomes) for k,ds in periods.items()}
    a=phases["all"]["lanes"]
    if [a[k]["selected"] for k in LANES]!=[493,90,37,39,129]:raise ValueError("sequence parity")
    return dict(status="PRO_PERSISTENT_HYBRID_RESEARCH_ONLY",cutoff=CUTOFF,parity=parity,phases=phases,horizon=H,fee_bps_per_side=FEE,
        independent_holdout=False,prospective_receipt=False,orders_enabled=False,live_adoption=False,strategy_adoption="HOLD",
        note="Post hoc fixed hypothesis after reviewed sequence results; not independent validation. Original PRO preserved, addition drawn only from ATR top2, two slots daily. Slot averages include all evaluation days and conservative unknown -100%; not portfolio return. Overlap and repeated symbols remain. No operational changes.")

def self_test():
    d="20260102";e="20260105"
    labs={(d,"A"):"two_votes_only",(d,"B"):"already_active",(e,"A"):"already_active"}
    c={d:choose(d,dict(atr=["A","B"],pro=["A"]),labs),e:choose(e,dict(atr=["A"],pro=[]),labs)}
    assert c[d]["pro_plus_persistent"]==["A","B"] and c[e]["pro_plus_persistent"]==["A"]
    assert c[d]["pro_persistent_only"]==[]
    assert choose(d,dict(atr=["A","B"],pro=["B"]),labs)["pro_plus_persistent"]==["B"]
    try:choose(d,dict(atr=["A","B"],pro=["C"]),labs)
    except ValueError:pass
    else:raise AssertionError("membership")
    def r(net):return dict(state="KNOWN",clean=net>=3,adverse=net<=-5,net_pct=net,mae_pct=-1.,mfe_pct=5.)
    z=evaluate([d,e],c,{(d,"A"):r(4.),(d,"B"):r(5.),(e,"A"):dict(state="UNKNOWN")})
    assert z["lanes"]["pro_plus_persistent"]["selected"]==3
    assert z["added_clean"]==1 and z["added_unknown"]==1 and z["added_adverse"]==1
    assert z["additional_signal_days"]==1
    assert z["delta_vs_pro"]["slot_mean_unknown_minus100_pct"]<0
    assert z["original_pro_preserved"]
    assert evaluate([],{}, {})["lanes"]["pro"]["selected"]==0
    print("PRO_PERSISTENT_UNION_CAP_OPPORTUNITY_ACCOUNTING_OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");a=p.parse_args()
    if a.self_test:self_test()
    else:
        try:print(json.dumps(run(os.environ["NOVA_VOLUME_RESEARCH_DSN"]),allow_nan=False))
        except Exception as e:print("PRO_PERSISTENT_HYBRID_BLOCKED",type(e).__name__);raise SystemExit(1) from None
