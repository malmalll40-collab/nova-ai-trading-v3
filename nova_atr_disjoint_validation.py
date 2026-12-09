"""Offline disjoint stock-panel validation of the previously fixed ATR candidates. No operating signals."""
import argparse,json,math
from pathlib import Path
from collections import defaultdict,Counter
import numpy as np
import pandas as pd
import nova_atr_reversal_research as a
import nova_atr_retest_filters as f
from nova_atr_regime_audit import decode,summarize

def filters(atr,ret,slope):
    out=['base']
    if atr<=.05:out.append('atr_le_5pct')
    if ret>=0:out.append('ret20_nonnegative')
    if slope>=0:out.append('ema_slope_nonnegative')
    if atr<=.05 and slope>=0:out.append('low_atr_ema_up')
    return out

def boundary(g,raw,days):
    last=g.iloc[-1];i=int(last.seq)+1
    if i>=len(days):return 'DATASET_END'
    key=(last.code,days[i])
    if key not in raw.index:return 'NEXT_ROW_ABSENT'
    row=raw.loc[key]
    try:
        o,h,l,c,v,d,sh,cap=[float(row[k]) for k in ['open','high','low','close','vol','delta','shares','cap']]
        if not all(math.isfinite(z) for z in [o,h,l,c,v,d,sh,cap]) or min(o,h,l,c,v,sh)<=0 or l>min(o,c) or h<max(o,c) or cap!=c*sh:return 'INVALID_OR_ZERO_VOLUME'
        if sh!=last.shares:return 'SHARES_CHANGED'
        if c-d!=last.close:return 'PRICE_LINK_BREAK'
    except (TypeError,ValueError):return 'INVALID_OR_ZERO_VOLUME'
    return 'OTHER_BOUNDARY'

def validation_panel(codes):
    ranked=f.ranked(codes)
    if len(ranked)<400:raise ValueError('PANEL_SIZE')
    return set(ranked[300:400])

def run(root,seed):
    old=a.panel
    try:
        a.panel=validation_panel;frames,days,idx,chosen,digests=a.recent(root)
    finally:a.panel=old
    if digests.get('NOVA_KRX_20231126_20261125.zip')!='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753':raise ValueError('STOCK_DIGEST')
    reg=decode(seed,days);groups=defaultdict(list);features=defaultdict(list);unknown=Counter();anchors=defaultdict(Counter);cutoff=days[-41]; candidates=[]
    for m in a.MARKETS:
        if len(chosen[m])!=100:raise ValueError('PANEL_SIZE')
        raw=frames[m].set_index(['code','day'])
        for g in a.segments(frames[m],days):
            if len(g)<a.WARMUP:continue
            panel='disjoint200';rows=[]
            f.replay(g,m,panel,rows,anchors)
            selected=[x for x in rows if x['method']=='confirm' or (x['method'] in ('retest_next_open','retest_confirm') and x['flags']['strength'])]
            if not selected:continue
            c=g.close;prev=c.shift();atr=pd.concat([g.high-g.low,(g.high-prev).abs(),(g.low-prev).abs()],axis=1).max(axis=1).rolling(14).mean().to_numpy();ret=c.pct_change(20,fill_method=None).to_numpy();slope=c.ewm(span=20,adjust=False).mean().pct_change(5,fill_method=None).to_numpy();px=c.to_numpy();lo=g.low.to_numpy();bar=g[['open','high','low','close','vol']].to_numpy(float);dates=g.day.to_numpy();ix={d:i for i,d in enumerate(dates)}
            delta=c.diff();u=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();d=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean();rsi=(100-100/(1+u/d.replace(0,np.nan))).where(d.ne(0),np.where(u>0,100,50)).to_numpy()
            for x in selected:
                method=x['method'];year=x['anchor'][:4];state=reg[m][x['anchor']];labels=('ALL','year/'+year,'panel/'+panel,'regime/'+state,'year/'+year+'/regime/'+state)
                for label in labels:
                    groups[(label,method,'base')].append(x)
                    if x['anchor']<=cutoff:groups[(label,method,'mature_anchor')].append(x)
                if 'net' not in x and x['state']!='UNKNOWN_EXIT':continue
                i=ix[x['anchor']];A=atr[i];s=px[i]-2*A;t=px[i]+3*A;stop=s-A
                touch=next(j for j in range(i+1,min(i+11,len(g))) if lo[j]<=s)
                if 'net' in x:e=touch+x['delay']
                elif method=='confirm':e=next(j for j in range(touch,min(touch+3,len(g))) if f.bullish(bar,rsi,j,s))+1
                else:
                    _,event=f.setup(bar,rsi,i,touch,s,A,t,stop);assert event is not None
                    e=event[1]+1 if method=='retest_next_open' else f.second_confirmation(bar,rsi,event[1],i,s,t,stop)[1]
                assert e is not None and 0<e<len(g) and stop<bar[e,0]<t
                if x['state']=='UNKNOWN_EXIT':unknown[(method,year,boundary(g,raw,days))]+=1
                k=e-1;v=(atr[k]/px[k],ret[k],slope[k]);assert all(math.isfinite(z) for z in v)
                if x['anchor']<=cutoff and ((method=='confirm' and v[1]>=0) or (method=='retest_next_open' and v[2]>=0) or (method=='retest_confirm' and v[1]>=0)):
                    candidates.append(dict(symbol=str(x['code'])+('.KS' if m=='KOSPI' else '.KQ'),signal_day=str(dates[k]),method=method,state=x['state'],stress=x.get('stress')))
                for label in labels:
                    features[(label,method)].append(v)
                    for name in filters(*v)[1:]:groups[(label,method,name)].append(x)
        print('replayed',m,flush=True)
    return dict(state='EXPLORATORY_ONLY',signal_authorized=False,orders_enabled=False,provider_calls=0,independent_holdout=False,disjoint_stock_panel=True,panel_size={m:len(chosen[m]) for m in a.MARKETS},source_sha256=digests,mature_anchor_cutoff=cutoff,unknown_exit_reasons={'/'.join(k):v for k,v in unknown.items()},feature_medians={'/'.join(k):dict(zip(['atr_pct','ret20','ema20_slope5'],map(float,np.median(v,axis=0)))) for k,v in features.items()},candidates=candidates,results={'/'.join(k):summarize(v) for k,v in groups.items()})
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=Path,required=True);p.add_argument('--output',type=Path,required=True);q=p.parse_args();q.output.write_text(json.dumps(run(q.root,json.loads(q.seed.read_text())),indent=2,allow_nan=False))
