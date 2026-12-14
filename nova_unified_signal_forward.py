"""Frozen prospective common-scope candidate contract; not an activated collector.

Caller must independently authenticate the run/artifact metadata, official
calendar, source prefix and opening time. Never export raw membership or
write to a registry. Local HMAC alone is not independent evidence.
"""
from datetime import date, datetime, timedelta, time
import hashlib
import hmac
import json
import math
import re
from zoneinfo import ZoneInfo
from collections import defaultdict
import numpy as np
import pandas as pd
import nova_composite_discovery as cd
import nova_composite_native_compare as native
import nova_pps_rre_original as orig
from research_energy_pro.pps_historical import selection_rows
from research_energy_pro.pps import features, flags

KST = ZoneInfo("Asia/Seoul")
FIRST = "20261214"
RULES = ("core_pps_up", "relative_turn_down")
POLICY = dict(version="UNIFIED_SIGNAL_FORWARD_V1", first_decision=FIRST,
    historical_report_sha256="882fad90eda2ee9a0e8494b53434d3c68d45b09658259beacccd79af2fbabd3a",
    markets=["KOSPI"], panel="PINNED_RECENT_400_PER_MARKET",
    baseline="SAME_REGIME_COMMON_ELIGIBILITY", candidates=list(RULES),
    min_known=100, min_days=30, hold_sessions=5, cost_bps_side=30,
    stress_bps_side=50, min_coverage=.95, unknown_loss_pct=-100,
    auto_apply=False, signal_authorized=False, orders_enabled=False)

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

def digest(q):
    return hashlib.sha256(canonical(q)).hexdigest()

def canonical(q):
    return json.dumps(q, sort_keys=True, separators=(",",":"), allow_nan=False).encode()

def valid_day(d):
    return isinstance(d,str) and re.fullmatch(r"[0-9]{8}",d) is not None and date.fromisoformat(d).strftime("%Y%m%d")==d

def calendar(days):
    need(bool(days) and list(days)==sorted(set(days)) and all(valid_day(d) for d in days),"CALENDAR")

def capture_rows(raw, idx, days):
    """Prospective entry point. Historical diagnostics cannot create receipts."""
    calendar(days)
    need(days[-1]>=FIRST,"DECISION_SCOPE")
    return candidate_rows(raw,idx,days)

def candidate_rows(raw,idx,days):
    """Outcome-free common feature kernel shared with historical preflight."""
    calendar(days)
    decision=days[-1]
    need(len(days)>=145,"DECISION_SCOPE")
    need(sorted(raw.BAS_DD.unique())==days and sorted(idx.day.unique())==days,"SOURCE_CUTOFF")
    need(not raw.duplicated(["BAS_DD","ISU_CD"]).any(),"STOCK_ID")
    reg=orig.regimes(idx,days)["KOSPI"][decision]
    if reg not in ("A","D"):
        return []
    chosen={}
    for m in orig.MARKETS:
        chosen[m]=set(orig.fixed_panel(raw.loc[raw.market.eq(m)&raw.BAS_DD.eq(days[0]),"ISU_CD"]))
        orig.verify_panel(m,chosen[m])
    # Existing native feature computation precedes panel restriction.
    base=selection_rows(raw,idx,days)
    latest=base[base.day.eq(decision)]
    lookup=features(raw,days,decision).set_index("code")
    ready=set(lookup[native.ready_features(lookup)].index)
    core=set(latest.loc[latest.core,"code"])
    base_codes=set(latest.code)
    raw_panel=raw.loc[raw.market.eq("KOSPI")&raw.ISU_CD.isin(chosen["KOSPI"]),cd.COLS].rename(columns=dict(zip(cd.COLS,cd.NAMES)))
    # Keep only contiguous segments ending at the decision date.
    parts=[cd.features(g).iloc[[-1]].copy() for g in cd.segments(raw_panel,days) if g.day.iloc[-1]==decision]
    if not parts:
        return []
    f=pd.concat(parts,ignore_index=True)
    rank=f.ret5.rank(pct=True)
    f["strength"]=rank.ge(.8)&(f.ret5.count()>=30)
    f=f[f.safe&f.code.isin(base_codes&ready)]
    rule="core_pps_up" if reg=="A" else "relative_turn_down"
    if reg=="A":
        hit={c for c in f.code if c in core and flags(lookup.loc[c].to_dict())["core_pps"] is True}
    else:
        hit=set(f.loc[cd.masks(f)["relative_turn"],"code"])
    return sorted((rule,str(c),bool(c in hit)) for c in f.code)

def check_rows(rows):
    need(isinstance(rows,list) and len(rows)<=400,"ROWS")
    seen=set();kinds=set()
    for rule,code,hit in rows:
        need(rule in RULES and isinstance(code,str) and re.fullmatch(r"[0-9A-Z]{6}",code) is not None and type(hit) is bool,"MEMBER")
        need(code not in seen,"DUPLICATE")
        seen.add(code);kinds.add(rule)
    need(len(kinds)<=1,"REGIME")

def commitment(rows,decision,entry,opening,source_sha,key,run_id):
    check_rows(rows)
    need(valid_day(decision) and valid_day(entry) and FIRST<=decision<entry,"DATE")
    need(isinstance(key,bytes) and len(key)==32,"KEY")
    need(isinstance(source_sha,str) and re.fullmatch("[0-9a-f]{64}",source_sha) is not None,"SOURCE_SHA")
    need(type(run_id) is int and run_id>0,"RUN_ID")
    op=datetime.fromisoformat(opening)
    need(op.tzinfo is not None and op.astimezone(KST).strftime("%Y%m%d")==entry,"OPEN")
    meta=dict(policy_sha256=digest(POLICY),decision_day=decision,entry_day=entry,
              opening=opening,source_sha256=source_sha,run_id=run_id)
    tag=hmac.new(key,canonical(dict(meta=meta,rows=sorted(rows))),hashlib.sha256).hexdigest()
    return dict(meta,commitment_hmac_sha256=tag,state="UNIFIED_PREOPEN_DRAFT",
                external_provenance_verified=False,signal_authorized=False,orders_enabled=False)

def verify(receipt,rows,key,days,created,source_sha,opening,run_id):
    # created/opening/source_sha must come from trusted callers, not the draft.
    calendar(days)
    d,e=receipt["decision_day"],receipt["entry_day"]
    need(d in days and days.index(d)+1<len(days) and days[days.index(d)+1]==e,"NEXT_SESSION")
    need(created.tzinfo is not None and opening.tzinfo is not None,"TIMEZONE")
    t=created.astimezone(KST);op=opening.astimezone(KST)
    need(t.strftime("%Y%m%d")==e and time(8)<=t.time()<time(8,55) and op-t>=timedelta(minutes=2),"PREOPEN")
    expect=commitment(rows,d,e,opening.isoformat(),source_sha,key,run_id)
    need(hmac.compare_digest(canonical(expect),canonical(receipt)),"COMMITMENT")
    return True

def outcomes(rows,decision,days,raw):
    """Private evaluation of committed membership only, after actual maturity."""
    check_rows(rows);calendar(days)
    need(decision in days and decision>=FIRST,"DECISION")
    i=days.index(decision)
    if i+5>=len(days):
        return None
    horizon=days[i:i+6]
    need(sorted(raw.BAS_DD.unique())==horizon,"OUTCOME_SCOPE")
    need(not raw.duplicated(["BAS_DD","ISU_CD"]).any(),"DUPLICATE_OUTCOME")
    raw=raw[raw.market.eq("KOSPI")&raw.ISU_CD.isin({c for _,c,_ in rows})]
    q=raw[cd.COLS].rename(columns=dict(zip(cd.COLS,cd.NAMES)))
    # cd.segments requires 120 bars; this six-day evaluation intentionally
    # validates the complete six-row path directly, including continuity.
    found={}
    for code,g in q.groupby("code"):
        g=g.sort_values("day")
        if list(g.day)!=horizon:
            continue
        try:
            a=g[cd.NAMES[2:]].apply(pd.to_numeric,errors="coerce")
            c,o,h,l,v,s,delta,cap=(a[k].to_numpy(float) for k in ("close","open","high","low","vol","shares","delta","cap"))
            if not np.isfinite(a.to_numpy()).all() or not (np.minimum.reduce([c,o,l,v,s])>0).all() or not (l<=np.minimum(c,o)).all() or not (h>=np.maximum(c,o)).all() or not (cap==c*s).all() or not (s[1:]==s[:-1]).all() or not (c[1:]-delta[1:]==c[:-1]).all():
                continue
            found[code]=(100*(c[-1]*.997/(o[1]*1.003)-1),100*(c[-1]*.995/(o[1]*1.005)-1),100*(min(l[1:])/o[1]-1))
        except (ValueError,TypeError,OverflowError):
            continue
    out=[]
    for rule,code,hit in rows:
        x=found.get(code)
        out.append(dict(rule=rule,hit=hit,known=x is not None,net=x[0] if x else None,
                        stress=x[1] if x else None,mae=x[2] if x else None))
    return out

def summarize(rows):
    out={}
    for rule in RULES:
        for arm in ("baseline","candidate"):
            a=[x for x in rows if x["rule"]==rule and (arm=="baseline" or x["hit"])]
            k=[x for x in a if x["known"]];n=len(a);u=n-len(k)
            out[rule+"_"+arm]=dict(signals=n,known=len(k),unknown=u,
                clean=sum(x["net"]>=3 and x["mae"]>-5 for x in k),
                adverse5=sum(x["mae"]<=-5 for x in k),
                stress_mean=sum(x["stress"] for x in k)/len(k) if k else None,
                conservative=(sum(x["stress"] for x in k)-100*u)/n if n else None)
    return dict(state="PRIVATE_OUTCOME_DIAGNOSTIC_ONLY",results=out,
                external_provenance_verified=False,independent_performance_verified=False,
                signal_authorized=False,orders_enabled=False,adoption="HOLD")

def review_committed(receipt,rows,key,days,created,source_sha,opening,run_id,raw,published_through):
    """Validate the local commitment before consuming any outcomes.
    External provenance must be authenticated separately by a trusted runner.
    """
    verify(receipt,rows,key,days,created,source_sha,opening,run_id)
    need(published_through in days,"PUBLICATION")
    i=days.index(receipt["decision_day"])
    if i+5>=len(days) or days[i+5]>published_through:
        return dict(state="PENDING_MATURITY",signal_authorized=False,orders_enabled=False,adoption="HOLD")
    return summarize(outcomes(rows,receipt["decision_day"],days,raw))
