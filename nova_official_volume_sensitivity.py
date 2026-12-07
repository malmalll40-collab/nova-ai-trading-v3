"""Historical official-volume sensitivity; not paired KIS replay or performance proof.
Use identical price history and frozen engine settings, perturb last observed
volume only with predeclared bounded ratios. No new provider requests.
"""
import math
from engine import Config, WARMUP, feature_frame, decide
from signal_quality import quality_gate
RATIOS=(0.95,0.90,0.80)
HORIZON=5

def diagnostics(rows):
    ordered=sorted(rows,key=lambda x:x['day'])
    return [dict(day=b['day'],prior_shares=a['shares'],shares=b['shares'],
                 price_chain_matches=b['Close']-b['delta']==a['Close'])
            for a,b in zip(ordered,ordered[1:]) if a['shares']!=b['shares']][:10]

def evaluate(frame):
    if len(frame)!=110 or not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError('WINDOW')
    cfg=Config.for_mode('스윙')
    f=feature_frame(frame,'스윙')
    if len(f)!=len(frame):raise ValueError('CLEANING')
    # Perturb only current day's volume while holding previous 20 days fixed.
    # Do not simulate a full alternative history or label this actual KIS volume.
    stats={str(x):dict(raw_changes=0,strict_changes=0,participation_changes=0,buy_count=0,mature_buys=0,positive_5d=0,net_5d_sum=0.) for x in (1.,*RATIOS)}
    for i in range(WARMUP-1,len(f)):
        baseline=None
        for ratio in (1.,*RATIOS):
            variant=f.iloc[:i+1].copy()
            if ratio!=1.:
                v=float(variant.iloc[-1]['Volume'])
                v2=math.floor(v*ratio)
                if v2<=0:raise ValueError('VOLUME')
                variant.at[variant.index[-1],'Volume']=v2
                variant.at[variant.index[-1],'vol_ratio']=v2/float(variant['Volume'].iloc[-21:-1].mean())
            d=decide(variant,cfg)
            q=quality_gate(variant,cfg,raw_signal=d.signal)
            state=(d.signal,q['strict_signal'],next(x['passed'] for x in q['checks'] if x['key']=='participation'))
            if baseline is None:baseline=state
            st=stats[str(ratio)]
            for key,x,y in zip(('raw_changes','strict_changes','participation_changes'),state,baseline):
                st[key]+=int(x!=y)
            if state[1]=='BUY':
                st['buy_count']+=1
                if i+HORIZON<len(f):
                    net=float(f.iloc[i+HORIZON].Close)/float(f.iloc[i+1].Open)-1-2*cfg.cost_bps/10000
                    st['mature_buys']+=1
                    st['positive_5d']+=int(net>0)
                    st['net_5d_sum']+=net
    for st in stats.values():
        n=st['mature_buys'];total=st.pop('net_5d_sum')
        st['mean_net_5d_pct']=round(100*total/n,4) if n else None
    return dict(state='HISTORICAL_SENSITIVITY_ONLY',evaluated_bars=len(f)-WARMUP+1,
                mature_decision_bars=len(f)-WARMUP+1-HORIZON,variants=stats,
                actual_kis_comparison=False,independent_holdout=False,full_nova_engine=False,
                research_only=True,signal_authorized=False,orders_enabled=False)
