"""Separate down-regime ATR preregistration, offline only; no storage or live calls."""
import math
import numpy as np
import nova_atr_forward_contract as base
import nova_atr_reversal_research as a
import nova_atr_retest_filters as f

RULES=("D1_FIRST_CONFIRM","D2_STRONG_SECOND","D3_STRONG_SECOND_STILL_DOWN")
POLICY=dict(version="ATR_DOWN_EXPLORATORY_V2",first_anchor=base.FIRST_ANCHOR.isoformat(),
    parent_policy_sha256=base.POLICY_SHA,regime="prior_completed_20_session_index_return_strictly_below_minus_3pct",
    rules=list(RULES),primary_rule=RULES[1],secondary_rule=RULES[2],
    first_rule_comparator=RULES[0],no_ret20_or_ema_filter=True,
    research_only=True,signal_authorized=False,orders_enabled=False)
POLICY_SHA=base.digest(POLICY)

def is_down(closes):
    """Last 21 completed exchange-session closes; no entry-session close."""
    if len(closes)!=21 or any(not math.isfinite(x) or x<=0 for x in closes):
        raise ValueError("INDEX_HISTORY")
    return closes[-1] < .97*closes[0]

def candidates(prefix,i,anchor_prior_closes,entry_prior_closes):
    """Prefix ends on signal close; index windows end before anchor / entry.
    Caller must verify market identity, calendar continuity, receipt hashes
    and source timestamps. Not a durable receipt or proof of observation.
    """
    down_anchor=is_down(anchor_prior_closes)
    down_entry=is_down(entry_prior_closes)
    n=len(prefix)
    if i<144 or i>=n:
        raise ValueError("ANCHOR_WARMUP")
    if not down_anchor or n-i>20:
        return []
    bars=prefix[["open","high","low","close","vol"]].to_numpy(float)
    atr,rsi,_,_=base.features(prefix)
    A=atr[i];ref=bars[i,3]
    if not math.isfinite(A) or not 0<A/ref<=.1:
        return []
    S=ref-2*A;T=ref+3*A;stop=S-A;k=n-1
    touch=next((j for j in range(i+1,min(i+11,n)) if bars[j,2]<=S),None)
    if touch is None:
        return []
    rules=[]
    conf=next((j for j in range(touch,min(touch+3,n)) if f.bullish(bars,rsi,j,S)),None)
    if conf==k:
        rules.append(RULES[0])
    _,event=f.setup(bars,rsi,i,touch,S,A,T,stop)
    if event is not None:
        rebound,j,_=event
        if bars[rebound,3]>=S+A:
            _,e=f.second_confirmation(bars,rsi,j,i,S,T,stop)
            if e==n:
                rules.append(RULES[1])
                if down_entry:
                    rules.append(RULES[2])
    return [dict(rule=r,anchor=str(prefix.day.iloc[i]),signal_day=str(prefix.day.iloc[k]),
        original_stop=float(S),new_stop=float(stop),target=float(T),atr=float(A),
        policy_sha256=POLICY_SHA,anchor_down=down_anchor,entry_prior_down=down_entry,
        research_only=True,signal_authorized=False,orders_enabled=False,
        independent_observation_verified=False) for r in rules]
