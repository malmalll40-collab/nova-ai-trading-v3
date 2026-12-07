"""Fixed historical official-only comparison, not an actual KIS replay.
Sample first-session inventory before looking at signals, report attrition.
Compare basic, strict and repeated-pattern rules on the same eligible dates.
One independent position per symbol/method (no overlapping 5-session windows).
No provider, DB write, financial gate, live authorization or strategy tuning.
"""
from hashlib import sha256
import math
import pandas as pd
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from nova_v582_signal_pattern import pattern
SAMPLE_PER_MARKET=100
RATIOS=(1.,.8)
HORIZON=5
METHODS=('basic','strict','pattern')
SALT='NOVA_OFFICIAL_FIXED_DEC04_V1'
def sample_keys(history,days,market):
    keys=[k for k,r in history.items() if k[0]==market and days[0] in r]
    return sorted(keys,key=lambda k:(sha256((SALT+':'+':'.join(k)).encode()).hexdigest(),k))[:SAMPLE_PER_MARKET]

def empty():
    return dict(eligible_dates=0,entries=0,positive=0,net_sum=0.,worst=None,mae_sum=0.,loss5=0)

def outcome(f,i,cfg):
    entry=float(f.iloc[i+1].Open);exit=float(f.iloc[i+HORIZON].Close)
    fee=cfg.cost_bps/10000
    net=100*(exit*(1-fee)/(entry*(1+fee))-1)
    mae=100*(float(f.Low.iloc[i+1:i+HORIZON+1].min())/entry-1)
    return net,mae

def replay(frame):
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=110:raise ValueError('WINDOW')
    result={}
    for ratio in RATIOS:
        history=[];stats={k:empty() for k in METHODS};last_exit={k:-1 for k in METHODS}
        # Current-row-only perturbation against actual preceding 20-day average.
        # The prior price features and EMA trajectory are identical.
        variant=f.copy()
        variant['Volume']=(f.Volume*ratio).map(math.floor)
        if (variant.Volume<=0).any():raise ValueError('VOLUME')
        variant['vol_ratio']=variant.Volume/f.Volume.shift(1).rolling(20).mean()
        for i in range(WARMUP-1,len(f)-HORIZON):
            d=decide(variant,cfg,i);q=quality_gate(variant,cfg,i,raw_signal=d.signal)
            history.append(dict(date=f.index[i].date().isoformat(),completed=True,price_close=float(f.iloc[i].Close),baseline=d.signal,risk_veto=bool(d.risk_veto)))
            if len(history)<20:continue
            p=pattern(history,'baseline')
            candidates=dict(basic=d.signal=='BUY' and not d.risk_veto,strict=q['strict_signal']=='BUY',pattern=p['status']=='RESEARCH_CANDIDATE')
            for k,selected in candidates.items():
                st=stats[k];st['eligible_dates']+=1
                if not selected or i<=last_exit[k]:continue
                net,mae=outcome(f,i,cfg)
                st['entries']+=1;st['positive']+=int(net>0);st['loss5']+=int(net<=-5)
                st['net_sum']+=net;st['mae_sum']+=mae
                st['worst']=net if st['worst'] is None else min(st['worst'],net)
                last_exit[k]=i+HORIZON
        result[str(ratio)]=stats
    return result

def audit(history,days,classify):
    from collections import Counter
    out={}
    for market in ('KOSPI','KOSDAQ'):
        keys=sample_keys(history,days,market)
        totals={str(r):{k:empty() for k in METHODS} for r in RATIOS};excluded=Counter();ready=0
        for key in keys:
            rows=history[key]
            reason,_,_=classify(rows,days)
            if reason!='READY':excluded[reason]+=1;continue
            frame=pd.DataFrame([rows[d][:5] for d in days],columns=['Open','High','Low','Close','Volume'],index=pd.to_datetime(days,format='%Y%m%d'))
            try:rr=replay(frame)
            except ValueError:excluded['REPLAY_INPUT_INVALID']+=1;continue
            ready+=1
            for ratio,methods in rr.items():
                for k,st in methods.items():
                    dest=totals[ratio][k]
                    for name in ('eligible_dates','entries','positive','loss5','net_sum','mae_sum'):dest[name]+=st[name]
                    if st['worst'] is not None:dest['worst']=st['worst'] if dest['worst'] is None else min(dest['worst'],st['worst'])
        for methods in totals.values():
            for st in methods.values():
                n=st['entries'];net=st.pop('net_sum');mae=st.pop('mae_sum')
                st['mean_net_pct']=round(net/n,4) if n>=10 else None
                st['mean_mae_pct']=round(mae/n,4) if n>=10 else None
                st['hit_pct']=round(100*st['positive']/n,2) if n>=10 else None
                st['worst']=round(st['worst'],4) if n>=10 else None
        out[market]=dict(sampled=len(keys),ready=ready,excluded=dict(excluded),variants=totals)
    return dict(state='HISTORICAL_NONOVERLAP_COMPARISON',markets=out,first_day=days[0],last_day=days[-1],sample_per_market=SAMPLE_PER_MARKET,
                common_mature_dates_per_ready_symbol=22,horizon_sessions=HORIZON,cost_bps_per_side=15,
                cross_symbol_overlap_possible=True,survivorship_selection_possible=True,financial_gate_applied=False,
                actual_kis_comparison=False,independent_holdout=False,full_nova_engine=False,research_only=True,signal_authorized=False,orders_enabled=False)
