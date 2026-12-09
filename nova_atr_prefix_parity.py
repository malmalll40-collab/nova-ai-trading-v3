"""Historical prefix parity diagnostic. No provider/DB calls or prospective claims."""
import argparse,json,math,time
from pathlib import Path
from collections import Counter
import nova_atr_reversal_research as a
import nova_atr_retest_filters as f
import nova_atr_forward_contract as c
from nova_atr_forward_source import history

def reference(g,i,vals,bar):
    atr,rsi,ret,slope=vals;n=len(g);A=atr[i];ref=bar[i,3]
    if not math.isfinite(A) or not 0<A/ref<=.1:return None,[]
    S=ref-2*A;T=ref+3*A;stop=S-A
    touch=next((j for j in range(i+1,min(i+11,n)) if bar[j,2]<=S),None)
    if touch is None:return None,[]
    out=[]
    conf=next((j for j in range(touch,min(touch+3,n)) if f.bullish(bar,rsi,j,S)),None)
    if conf is not None and ret[conf]>=0:out.append((conf,'R1_RET20'))
    state,event=f.setup(bar,rsi,i,touch,S,A,T,stop)
    if event is not None:
        rebound,j,_=event
        if f.flags(bar,touch,rebound,j,A,S)['strength']:
            if bar[j,2]>stop and bar[j,1]<T and slope[j]>=0:out.append((j,'R4_EMA20'))
            st,e=f.second_confirmation(bar,rsi,j,i,S,T,stop)
            if e is not None and ret[e-1]>=0:out.append((e-1,'R3_RET20'))
    return touch,out

def inspect(g,i,vals,bar):
    touch,expected=reference(g,i,vals,bar)
    if touch is None:return None,[]
    points={touch,min(i+19,len(g)-1)}|{j for j,_ in expected}
    return touch,[(k,sorted(rule for j,rule in expected if j==k),c.candidates(g.iloc[:k+1],i)) for k in sorted(points)]

def run(root):
    start=time.monotonic();frames,days,chosen=history(root)
    counts=Counter();states=Counter();errors=[]
    for m in a.MARKETS:
        c.verify_panel(m,chosen[m])
        for g in a.segments(frames[m],days):
            if len(g)<a.WARMUP:continue
            vals=c.features(g);bar=g[['open','high','low','close','vol']].to_numpy(float)
            for i in range(a.WARMUP-1,len(g)):
                if g.seq.iloc[i]%a.STEP:continue
                counts['anchors']+=1;touch,observations=inspect(g,i,vals,bar)
                if touch is None:continue
                counts['touches']+=1
                for k,expected,got in observations:
                    counts['prefixes']+=1;counts['expected_candidates']+=len(expected)
                    observed=sorted(x['rule'] for x in got)
                    if observed!=expected:errors.append([m,str(g.code.iloc[0]),str(g.day.iloc[i]),str(g.day.iloc[k]),expected,observed])
                    for x in got:
                        counts[x['rule']]+=1
                        if k+1>=len(g):st='UNKNOWN_ENTRY'
                        elif not x['new_stop']<bar[k+1,0]<x['target']:st='CANCEL_GAP'
                        else:
                            q=a.outcome(bar,k+1,bar[k+1,0],x['new_stop'],x['target']);st=q[1] if q else 'UNKNOWN_EXIT'
                        states[(x['rule'],st)]+=1
    return dict(source_sha256=c.STOCK_SHA,policy_sha256=c.POLICY_SHA,panels={m:len(v) for m,v in chosen.items()},counts=dict(counts),outcomes={'/'.join(k):v for k,v in states.items()},mismatch_count=len(errors),mismatch_examples=errors[:20],elapsed_seconds=round(time.monotonic()-start,3),historical_only=True,independent_holdout=False,provider_calls=0,signal_authorized=False,orders_enabled=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    q=run(args.root);args.output.write_text(json.dumps(q,indent=2,allow_nan=False))
    if q['mismatch_count']:raise SystemExit(1)
