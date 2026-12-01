"""Exploratory walk-forward policy replay, never live selection or promotion.

One fixed candidate lane per session, at most two slots. Select using only
strictly earlier matured outcomes in the same prior-index market context.
The two-slot opportunity average is not a portfolio return. Unanchored
historical reconstruction cannot establish prospective evidence.
"""
from research_energy_pro.comparison import checked_rows, metrics

LANES=("five_core_matched","atr","energy","pro")
BASE=LANES[0]
H=5
FEE=60
MIN_SIGNALS=30
MIN_SIGNAL_DAYS=12
MIN_GAIN_PP=.10

def regime_key(context):
    if not isinstance(context,dict):return None
    out=[]
    for m in ("KOSPI","KOSDAQ"):
        trend,vol=context.get(m,("UNKNOWN","UNKNOWN"))
        if trend not in ("UP","DOWN","SIDEWAYS") or vol not in ("HIGH","NORMAL"):return None
        out.extend((trend,vol))
    return tuple(out)

def score(daily):
    rows=[r for _,rr in daily for r in rr]
    m=metrics(rows)
    if any(r["state"]=="PENDING" for r in rows):
        raise ValueError("unmatured training outcome")
    n=len(daily)
    slots=2*n
    known=[r for r in rows if r["state"]=="KNOWN"]
    total=sum(r["net_pct"] for r in known)
    days=len({d for d,rr in daily if rr})
    return dict(**m,recorded_days=n,signal_days=days,
        slot_mean_unknown_zero_pct=total/slots if slots else None,
        slot_mean_unknown_minus100_pct=(total-100*m["unknown"])/slots if slots else None,
        slot_adverse_pct=100*m["adverse_conservative"]/slots if slots else None,
        sufficient=m["mature"]>=MIN_SIGNALS and days>=MIN_SIGNAL_DAYS
          and m["unknown_pct"] is not None and m["unknown_pct"]<=5)

def pick(history):
    """Deterministic fixed policy. No current-session or subsequent outcomes."""
    s={lane:score(history[lane]) for lane in LANES}
    b=s[BASE]
    if not b["sufficient"]:return BASE,"BASELINE_INSUFFICIENT"
    candidates=[]
    for lane in LANES[1:]:
        a=s[lane]
        if not a["sufficient"]:continue
        if (a["slot_mean_unknown_minus100_pct"]-b["slot_mean_unknown_minus100_pct"]>=MIN_GAIN_PP
            and a["slot_mean_unknown_zero_pct"]>b["slot_mean_unknown_zero_pct"]
            and a["slot_adverse_pct"]<=b["slot_adverse_pct"]
            and a["adverse_pct"]<=b["adverse_pct"]):
            candidates.append(lane)
    if not candidates:return BASE,"BASELINE_NO_QUALIFIED_ALTERNATIVE"
    best=max(candidates,key=lambda x:(s[x]["slot_mean_unknown_minus100_pct"],-LANES.index(x)))
    return best,"EXPLORATORY_PAST_ONLY_POLICY"

def replay(report,calendar,base,contexts):
    if calendar!=sorted(set(calendar)) or not calendar or report.get("prospective_receipt") is not False or report.get("orders_enabled") is not False:
        raise ValueError("research provenance/calendar")
    results=report.get("results",[])
    by_day={r["day"]:r for r in results}
    if len(by_day)!=len(results) or len(results)!=report["draft_count"] or not set(by_day)<=set(calendar):
        raise ValueError("draft calendar")
    keys={d:regime_key(contexts.get(d)) for d in calendar}
    by_lane={}
    for i,d in enumerate(calendar):
        if d not in by_day:continue
        r=by_day[d]
        by_lane[d]={}
        for lane in LANES:
            q={"strategies":{lane:base[d]}} if lane==BASE else r
            rows=checked_rows(q,lane,H,FEE,i+H<len(calendar))
            if len(rows)>2:raise ValueError("two-slot cap")
            by_lane[d][lane]=rows
    trace=[];mature_picks=[];mature_base=[];reasons={}
    for i,d in enumerate(calendar):
        if d not in by_lane:continue
        # A training signal from day j is usable only when its fifth close is
        # strictly before the current signal date (j+5 < i).
        eligible=calendar[:max(0,i-H)]
        missing_prior=[x for x in eligible if x not in by_lane]
        comparable=[x for x in eligible if keys[d] is not None and keys[x]==keys[d] and x in by_lane]
        if keys[d] is None:
            lane,reason=BASE,"BASELINE_UNKNOWN_CONTEXT"
        elif missing_prior:
            lane,reason=BASE,"BASELINE_MISSING_TRAINING_RECORD"
        else:
            history={s:[(x,by_lane[x][s]) for x in comparable] for s in LANES}
            lane,reason=pick(history)
        chosen=by_lane[d][lane]
        reasons[reason]=reasons.get(reason,0)+1
        trace.append(dict(day=d,lane=lane,reason=reason,
            eligible_prior_sessions=len(eligible),same_context_sessions=len(comparable),
            latest_training_exit=calendar[calendar.index(comparable[-1])+H] if comparable else None,
            selected=len(chosen),mature=i+H<len(calendar)))
        if i+H<len(calendar):
            mature_picks.append((d,chosen));mature_base.append((d,by_lane[d][BASE]))
    a,b=score(mature_picks),score(mature_base)
    return dict(status="EXPLORATORY_WALK_FORWARD_ONLY",horizon=H,fee_bps_per_side=FEE,
        expected_sessions=len(calendar),recorded_sessions=len(results),
        missing_sessions=[d for d in calendar if d not in by_day],policy_trace=trace,
        policy_reasons=reasons,adaptive=a,baseline=b,
        slot_stress_gain_pp=None if a["slot_mean_unknown_minus100_pct"] is None else a["slot_mean_unknown_minus100_pct"]-b["slot_mean_unknown_minus100_pct"],
        formal_validation_ready=False,strategy_adoption="HOLD",orders_enabled=False,
        calendar_verified=False,inventory_verified=False,prospective_receipt=False,
        note="Strict prior fifth-close embargo. Matched recorded days only; missing days are not cash. No portfolio, independent evidence or live ranking.")

def self_test():
    from datetime import date,timedelta
    cal=[(date(2026,1,1)+timedelta(days=i)).strftime("%Y%m%d") for i in range(28)]
    ctx={d:dict(KOSPI=("UP","NORMAL"),KOSDAQ=("UP","NORMAL")) for d in cal}
    def row(code,state,net):
        r=dict(code=code,horizon=5,fee_bps_per_side=60,state=state)
        if state=="KNOWN":r.update(net_pct=net,mae_pct=-1.,mfe_pct=6.,clean=net>=3,adverse=False)
        return r
    rs=[];base={}
    for i,d in enumerate(cal):
        state="KNOWN" if i+5<len(cal) else "PENDING"
        core=[row("000001",state,1.),row("000002",state,1.)]
        pro=[row("000003",state,4.),row("000004",state,4.)]
        base[d]=core
        rs.append(dict(day=d,strategies=dict(atr=pro,energy=pro,pro=pro)))
    def rep(rows):return dict(results=rows,draft_count=len(rows),prospective_receipt=False,orders_enabled=False)
    a=replay(rep(rs),cal,base,ctx)
    assert a["policy_trace"][19]["lane"]==BASE
    assert a["policy_trace"][20]["lane"]=="atr"
    assert a["policy_trace"][20]["latest_training_exit"]==cal[19]
    assert a["policy_trace"][20]["same_context_sessions"]==15
    assert a["slot_stress_gain_pp"]>0
    # Current and future outcome mutations may change score, not today's choice.
    rs2=[dict(r,strategies=dict(r["strategies"])) for r in rs]
    for i in range(20,len(cal)):
        for lane in LANES[1:]:
            rs2[i]["strategies"][lane]=[dict(x,net_pct=-10.,clean=False,adverse=True) if x["state"]=="KNOWN" else x for x in rs2[i]["strategies"][lane]]
    assert replay(rep(rs2),cal,base,ctx)["policy_trace"][20]==a["policy_trace"][20]
    gap=replay(rep(rs[1:]),cal,base,ctx)
    assert gap["policy_trace"][-1]["reason"]=="BASELINE_MISSING_TRAINING_RECORD"
    assert replay(rep([]),cal,{}, {})["adaptive"]["slot_mean_unknown_minus100_pct"] is None
    assert replay(rep(rs),cal,base,{})["policy_trace"][-1]["reason"]=="BASELINE_UNKNOWN_CONTEXT"
    assert a["strategy_adoption"]=="HOLD" and not a["formal_validation_ready"]
    print("ADAPTIVE_SYNTHETIC_OK; embargo, missing data, deterministic policy; no live evidence")

if __name__=="__main__":self_test()
