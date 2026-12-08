"""Read-only exploratory frozen ATR retest, recent three-year panel."""
import argparse,hashlib,json
from collections import Counter,defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
import nova_atr_reversal_research as a
METHODS=('confirm','retest_limit','retest_next_open','retest_confirm')
FILTERS=('base','strength','quiet','higher_low','quiet_higher','all_three')
def flags(g,touch,rebound,j,A,s):
    strong=g[rebound,3]>=s+A
    quiet=g[j,4]<=.8*np.mean(g[touch:rebound+1,4])
    higher=g[j,2]>=np.min(g[touch:rebound+1,2])+.1*A
    return dict(base=True,strength=bool(strong),quiet=bool(quiet),higher_low=bool(higher),quiet_higher=bool(quiet and higher),all_three=bool(strong and quiet and higher))
def bullish(g,rsi,j,s):
    return g[j,3]>=s and g[j,3]>g[j,0] and g[j,3]>g[j-1,3] and rsi[j]>rsi[j-1]
def setup(g,rsi,i,touch,s,A,t,stop):
    n=len(g)
    conf=next((j for j in range(touch,min(touch+3,n)) if bullish(g,rsi,j,s)),None)
    if conf is None:return 'UNKNOWN_FIRST' if touch+3>n else 'NO_FIRST_CONFIRM',None
    rebound=None
    for j in range(touch,min(conf+5,n)):
        if g[j,2]<=stop or g[j,1]>=t:return 'INVALID_BEFORE_REBOUND',None
        if j>=conf and g[j,3]>=s+.5*A:
            rebound=j;break
    if rebound is None:return 'UNKNOWN_REBOUND' if conf+5>n else 'NO_REBOUND_DISTANCE',None
    limit=s+.25*A;end=min(rebound+10,i+17)
    for j in range(rebound+1,min(end+1,n)):
        o,h,l,c=g[j,:4]
        if o<=stop or o>=t:return 'INVALID_RETEST_GAP',None
        if l<=limit:return 'RETEST',(rebound,j,limit)
        if h>=t:return 'TARGET_BEFORE_RETEST',None
    return ('UNKNOWN_RETEST' if end>=n else 'NO_RETEST'),None
def second_confirmation(g,rsi,j,i,s,t,stop):
    end=min(j+2,i+19)
    for k in range(j,min(end+1,len(g))):
        if g[k,2]<=stop or g[k,1]>=t:return 'INVALID_BEFORE_CONFIRM',None
        if bullish(g,rsi,k,s):return 'CONFIRMED',k+1
    return ('UNKNOWN_SECOND' if end>=len(g) else 'NO_SECOND_CONFIRM'),None
def replay(df,market,panel,records,anchors):
    if len(df)<a.WARMUP:return
    g=df[['open','high','low','close','vol']].to_numpy(float);c=df.close;prev=c.shift()
    atr=pd.concat([df.high-df.low,(df.high-prev).abs(),(df.low-prev).abs()],axis=1).max(axis=1).rolling(14,min_periods=14).mean().to_numpy()
    delta=c.diff();u=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();d=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean();rsi=(100-100/(1+u/d.replace(0,np.nan))).where(d.ne(0),np.where(u>0,100,50)).to_numpy()
    days=df.day.to_numpy();seq=df.seq.to_numpy();code=df.code.iloc[0];n=len(g)
    for i in range(a.WARMUP-1,n):
        A=atr[i];ref=g[i,3]
        if seq[i]%a.STEP or not np.isfinite(A) or not 0<A/ref<=.1:continue
        s=ref-2*A;t=ref+3*A;stop=s-A
        key=(market,panel);anchors[key]['anchors']+=1
        touch=next((j for j in range(i+1,min(i+11,n)) if g[j,2]<=s),None)
        if touch is None:
            anchors[key]['watch_unknown' if i+10>=n else 'no_touch']+=1;continue
        anchors[key]['touches']+=1
        state,event=setup(g,rsi,i,touch,s,A,t,stop);anchors[key][state]+=1
        matched=event is not None
        f=flags(g,touch,event[0],event[1],A,s) if matched else {k:k=='base' for k in FILTERS}
        def rec(method,state,**kw):records.append(dict(market=market,panel=panel,code=code,anchor=str(days[i]),method=method,state=state,matched_retest=matched,flags=f,**kw))
        def emit(method,e,entry,intraday=False):
            if e>=n:rec(method,'UNKNOWN_ENTRY');return
            if not stop<entry<t:rec(method,'CANCEL_GAP');return
            q=a.outcome(g,e,entry,stop,t,intraday=intraday)
            if q is None:rec(method,'UNKNOWN_EXIT');return
            ratio,st,_=q;rec(method,st,net=100*(ratio*(1-.0015)/(1+.0015)-1),stress=100*(ratio*(1-.003)/(1+.003)-1),gap_entry=False,delay=int(e-touch))
        conf=next((j for j in range(touch,min(touch+3,n)) if bullish(g,rsi,j,s)),None)
        if conf is None:rec('confirm','UNKNOWN_CONFIRM' if touch+3>n else 'NO_CONFIRM')
        else:emit('confirm',conf+1,g[conf+1,0] if conf+1<n else np.nan)
        if not matched:
            for method in METHODS[1:]:rec(method,state)
            continue
        rebound,j,limit=event
        emit('retest_limit',j,min(g[j,0],limit),intraday=g[j,0]>limit)
        if g[j,2]<=stop or g[j,1]>=t:rec('retest_next_open','INVALID_RETEST_BAR')
        else:emit('retest_next_open',j+1,g[j+1,0] if j+1<n else np.nan)
        st,e=second_confirmation(g,rsi,j,i,s,t,stop)
        if e is None:rec('retest_confirm',st)
        else:emit('retest_confirm',e,g[e,0] if e<n else np.nan)
def ranked(codes):return sorted(set(codes),key=lambda s:(hashlib.sha256(('NOVA_ATR_REVERSAL_FIXED_V1:'+s).encode()).hexdigest(),s))
def run(root):
    original=a.panel
    try:
        a.panel=lambda codes:set(ranked(codes)[:300]);frames,days,idx,chosen,digests=a.recent(root)
    finally:a.panel=original
    if len(days)!=729 or days[0]!='20231127' or days[-1]!='20261125' or digests.get('NOVA_KRX_20231126_20261125.zip')!='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753':raise ValueError('SOURCE_SCOPE')
    records=[];anchors=defaultdict(Counter)
    for m in a.MARKETS:
        if len(chosen[m])!=300:raise ValueError('PANEL_SIZE')
        first=set(ranked(chosen[m])[:200])
        for g in a.segments(frames[m],days):replay(g,m,'original400' if g.code.iloc[0] in first else 'new200',records,anchors)
        print('replayed',m,len(records),flush=True)
    groups=defaultdict(list)
    for x in records:
        if x['method'] not in ('retest_next_open','retest_confirm'):continue
        for label in ('ALL',x['panel'],x['market'],x['panel']+'/'+x['market']):
            for f in FILTERS:
                if x['flags'][f]:groups[(label,x['method'],f)].append(x)
    result={}
    for k,v in groups.items():
        q=a.summarize(v);done=[x for x in v if 'net' in x];q['mean_entry_delay']=float(np.mean([x['delay'] for x in done])) if done else None
        q['loss_le_10_pct']=100*sum(x['net']<=-10 for x in done)/len(done) if done else None
        q['unique_stocks']=len(set((x['market'],x['code']) for x in done));result['/'.join(k)]=q
    return dict(state='EXPLORATORY_ONLY',signal_authorized=False,orders_enabled=False,independent_holdout=False,source_sha256=digests,observed_sessions=len(days),panel_size={m:len(chosen[m]) for m in a.MARKETS},anchors={'/'.join(k):dict(v) for k,v in anchors.items()},results=result)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();args.output.write_text(json.dumps(run(args.root),indent=2,allow_nan=False))
