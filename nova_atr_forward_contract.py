"""Prospective ATR candidate contract, offline research only.

No collectors, provider calls, scheduler, production database or order actions.
Caller must verify official archive receipts and actual calendar/open times.
A supplied timestamp is not independent evidence of actual observation.
"""
from datetime import date,datetime,timedelta
import hashlib,json,math
import numpy as np
import pandas as pd
import nova_atr_reversal_research as a
import nova_atr_retest_filters as f
from krx_publication import local,latest_published

VERSION='ATR_FORWARD_V2'
# Owner-approved prospective observation re-anchor, before first stored batch.
FIRST_ANCHOR=date(2026,12,9)
STOCK_SHA='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753'
RULES=('R1_RET20','R4_EMA20','R3_RET20')
PANEL_SHA={'KOSPI':'a67552fe01618064dd46e574ba4f967567c0159040ad40ac473e5695335e2c4a','KOSDAQ':'779ec5c9a97bddb1ecc6166d27e97eb5133008deb926d23ed14fc1f5f1c909ef'}
POLICY=dict(version=VERSION,first_anchor=FIRST_ANCHOR.isoformat(),anchor_step=40,phase='new_prospective_phase',warmup=145,watch=10,hold=20,atr_limit=.1,original_stop_atr=2,original_target_atr=3,new_stop_atr=3,first_rebound_atr=.5,strong_rebound_atr=1,retest_atr=.25,base_cost_bps=15,stress_cost_bps=30,panel_per_market=400,panel_seed='NOVA_ATR_REVERSAL_FIXED_V1:',historical_stock_sha256=STOCK_SHA,panel_sha256=PANEL_SHA,rules=list(RULES),signal_authorized=False,orders_enabled=False)
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
POLICY_SHA=digest(POLICY)

def panel(codes):
    ranked=f.ranked(codes)
    if len(ranked)<400:raise ValueError('PANEL_SIZE')
    return ranked[:400]

def verify_panel(market,codes):
    if market not in PANEL_SHA or len(codes)!=400 or len(set(codes))!=400 or digest(sorted(codes))!=PANEL_SHA[market]:raise ValueError('PANEL')

def receipt_hash(q):
    return digest({k:v for k,v in q.items() if k!='receipt_sha256'})

def features(g):
    c=g.close;d=c.diff();u=d.clip(lower=0).ewm(alpha=1/14,adjust=False).mean();loss=(-d.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rsi=(100-100/(1+u/loss.replace(0,np.nan))).where(loss.ne(0),np.where(u>0,100,50)).to_numpy()
    atr=pd.concat([g.high-g.low,(g.high-c.shift()).abs(),(g.low-c.shift()).abs()],axis=1).max(axis=1).rolling(14).mean().to_numpy()
    return atr,rsi,c.pct_change(20,fill_method=None).to_numpy(),c.ewm(span=20,adjust=False).mean().pct_change(5,fill_method=None).to_numpy()

def candidates(g,i):
    """Evaluate only a prefix ending on the decision bar; no next open access."""
    n=len(g)
    if i<144 or i>=n:raise ValueError('ANCHOR_WARMUP')
    if n-i>20:return []
    bar=g[['open','high','low','close','vol']].to_numpy(float)
    atr,rsi,ret,slope=features(g);A=atr[i];ref=bar[i,3]
    if not math.isfinite(A) or not 0<A/ref<=.1:return []
    S=ref-2*A;T=ref+3*A;stop=S-A;k=n-1
    touch=next((j for j in range(i+1,min(i+11,n)) if bar[j,2]<=S),None)
    if touch is None:return []
    found=[]
    conf=next((j for j in range(touch,min(touch+3,n)) if f.bullish(bar,rsi,j,S)),None)
    if conf==k and ret[k]>=0:found.append('R1_RET20')
    state,event=f.setup(bar,rsi,i,touch,S,A,T,stop)
    if event is not None:
        rebound,j,_=event
        if bar[rebound,3]>=S+A:
            if j==k and bar[j,2]>stop and bar[j,1]<T and slope[k]>=0:found.append('R4_EMA20')
            st,e=f.second_confirmation(bar,rsi,j,i,S,T,stop)
            if e==n and ret[k]>=0:found.append('R3_RET20')
    return [dict(rule=rule,anchor=str(g.day.iloc[i]),signal_day=str(g.day.iloc[k]),anchor_close=float(ref),atr=float(A),original_stop=float(S),new_stop=float(stop),target=float(T)) for rule in found]

def observe(frame,sessions,now,next_open,market,allowed_codes,archive_sha):
    """Validate an already verified normalized stock prefix, create candidate receipts.

    sessions must contain the complete reviewed exchange calendar from the start
    of supplied history through the next open. Caller supplies an independently
    verified archive hash and actual next-session open; these are NOT certified here.
    """
    now=local(now);op=local(next_open);ds=list(sessions)
    verify_panel(market,allowed_codes)
    if not isinstance(archive_sha,str) or len(archive_sha)!=64 or any(c not in '0123456789abcdef' for c in archive_sha):raise ValueError('ARCHIVE_DIGEST')
    published=latest_published(now,ds)
    if published is None or now>=op:raise ValueError('LATE_OR_UNPUBLISHED')
    pos=ds.index(published)
    if pos+1>=len(ds) or op.date()!=ds[pos+1] or now.date()!=op.date():raise ValueError('NEXT_OPEN_SCOPE')
    if FIRST_ANCHOR not in ds:raise ValueError('ANCHOR_CALENDAR')
    origin=ds.index(FIRST_ANCHOR);days=[d.strftime('%Y%m%d') for d in ds[:pos+1]]
    if frame.empty or not frame.day.isin(days).all() or not frame.code.isin(allowed_codes).all():raise ValueError('INPUT_SCOPE')
    # Same validity/continuity criteria as historical research; never bridge a gap.
    rows=[];covered=set()
    for g in a.segments(frame,days):
        if len(g)<a.WARMUP or g.day.iloc[-1]!=days[-1]:continue
        covered.add(str(g.code.iloc[0]))
        for i in range(max(a.WARMUP-1,len(g)-20),len(g)):
            offset=int(g.seq.iloc[i])-origin
            if offset<0 or offset%a.STEP:continue
            for q in candidates(g,i):
                q.update(market=market,code=str(g.code.iloc[0]),policy_sha256=POLICY_SHA,archive_sha256=archive_sha,observed_at=now.isoformat(),expected_entry_day=op.date().strftime('%Y%m%d'),expected_open_at=op.isoformat(),research_only=True,signal_authorized=False,orders_enabled=False,independent_observation_verified=False)
                q['id']=digest({k:q[k] for k in ('market','code','anchor','rule','policy_sha256')})
                q['receipt_sha256']=receipt_hash(q)
                rows.append(q)
    return dict(state='OFFLINE_CANDIDATE_RECEIPTS',policy_sha256=POLICY_SHA,asof=published.isoformat(),rows=rows,panel_count=400,eligible_history_count=len(covered),unverified_or_insufficient_count=400-len(covered),complete_panel_review=len(covered)==400,provider_calls=0,signal_authorized=False,orders_enabled=False,independent_observation_verified=False)

def settle(receipt,frame,days):
    """Re-evaluate an immutable candidate on supplied verified outcome bars.
    Does not certify archive authenticity, actual fills or timestamp provenance.
    """
    if receipt.get('receipt_sha256')!=receipt_hash(receipt):raise ValueError('RECEIPT_CONTENT')
    if receipt.get('policy_sha256')!=POLICY_SHA or receipt.get('rule') not in RULES:raise ValueError('POLICY')
    if receipt.get('id')!=digest({k:receipt[k] for k in ('market','code','anchor','rule','policy_sha256')}):raise ValueError('RECEIPT_ID')
    if not local(datetime.fromisoformat(receipt['observed_at']))<local(datetime.fromisoformat(receipt['expected_open_at'])):raise ValueError('LATE_RECEIPT')
    entry_day=receipt['expected_entry_day'];signal_day=receipt['signal_day']
    op=local(datetime.fromisoformat(receipt['expected_open_at']));obs=local(datetime.fromisoformat(receipt['observed_at']))
    if op.strftime('%Y%m%d')!=entry_day or obs.date()!=op.date():raise ValueError('RECEIPT_DATE')
    if days!=sorted(set(days)) or signal_day not in days or entry_day not in days or days.index(entry_day)!=days.index(signal_day)+1:raise ValueError('SESSION_ORDER')
    if frame.empty or set(frame.code)!={receipt['code']} or not frame.day.isin(days).all():raise ValueError('OUTCOME_SCOPE')
    S,A,T,stop=[receipt[k] for k in ('original_stop','atr','target','new_stop')]
    if not all(math.isfinite(v) for v in (S,A,T,stop)) or A<=0 or not math.isclose(S-A,stop) or not math.isclose(S+5*A,T):raise ValueError('LEVELS')
    for g in a.segments(frame,days):
        dates=list(g.day)
        if entry_day not in dates:continue
        # The pre-entry bar must remain in the same verified continuous segment.
        e=dates.index(entry_day)
        if e==0 or dates[e-1]!=signal_day:break
        entry=float(g.open.iloc[e])
        if not stop<entry<T:return dict(state='CANCEL_GAP',entry=None,orders_enabled=False)
        q=a.outcome(g[['open','high','low','close','vol']].to_numpy(float),e,entry,stop,T)
        if q is None:break
        ratio,state,_=q
        return dict(state=state,entry=entry,net_pct=100*(ratio*(1-.0015)/(1+.0015)-1),stress_pct=100*(ratio*(1-.003)/(1+.003)-1),orders_enabled=False)
    return dict(state='PENDING_OR_DATA_BREAK',entry=None,orders_enabled=False)
