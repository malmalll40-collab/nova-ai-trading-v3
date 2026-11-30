"""Bounded historical chart replay. Current fixed rule definitions, not archived recommendations."""
import csv, hashlib, io, math
from datetime import date
from engine import Config, WARMUP, decide, feature_frame
from core_comparison import _core_at
import pandas as pd

INDEX_SHA='65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81'
ATR_SHA='32a23842cdc44eb0c8e887119909bd86b343293baf266c1e41270f7a4f3cf08f'
def read_index(cur,market):
    cur.execute("SELECT body FROM public.nova_chart_index_seed_20261125 WHERE id='index_20261125'")
    r=cur.fetchone()
    if not r:raise ValueError('INDEX_MISSING')
    b=bytes(r[0])
    if len(b)!=33511 or hashlib.sha256(b).hexdigest()!=INDEX_SHA:raise ValueError('INDEX_HASH')
    rows=list(csv.DictReader(io.StringIO(b.decode('ascii'))))
    if len(rows)!=1458 or len({(x['day'],x['market']) for x in rows})!=1458:raise ValueError('INDEX_COUNT')
    values={date.fromisoformat(x['day']).isoformat():float(x['close']) for x in rows if x['market']==market}
    if len(values)!=729 or any(not math.isfinite(v) or v<=0 for v in values.values()):raise ValueError('INDEX_FORMAT')
    return values

def atr_dates(cur,symbol,dates):
    cur.execute('SELECT day,symbol FROM public.nova_atr_chart_dates_20261127 ORDER BY day COLLATE "C",symbol COLLATE "C" LIMIT 494')
    rows=cur.fetchall()
    if len(rows)!=493 or len(set(rows))!=493 or hashlib.sha256('\n'.join(d+','+s for d,s in rows).encode('ascii')).hexdigest()!=ATR_SHA:
        raise ValueError('ATR_HASH')
    keys={x.replace('-','') for x in dates}
    return sorted(d for d,s in rows if s==symbol and d in keys)

def replay(days,bars,meta,visible,market):
    """Only contiguous positive-volume segments; no future outcomes; EMA starts at available segment.
    meta[day]=(delta,shares,cap), raw OHLCV for same symbol and market.
    """
    wanted={d.replace('-','') for d in visible};segments=[];seg=[];prev=None
    for d in sorted(days):
        b=bars.get(d);m=meta.get(d)
        good=bool(b and m and b[4]>0 and m[1]>0 and m[2]==b[3]*m[1])
        if not good:
            if seg:segments.append(seg)
            seg=[];prev=None;continue
        if prev and (b[3]-m[0]!=prev[0] or m[1]!=prev[1]):
            if seg:segments.append(seg)
            seg=[]
        seg.append(d);prev=(b[3],m[1])
    if seg:segments.append(seg)
    ema={};observations=[]
    cfg=Config.for_mode('스윙')
    for seg in segments:
        if not wanted.intersection(seg) or len(seg)<WARMUP:continue
        frame=pd.DataFrame([bars[d] for d in seg],columns=['Open','High','Low','Close','Volume'],index=pd.to_datetime(seg,format='%Y%m%d'))
        f=feature_frame(frame,'스윙')
        for i,d in enumerate(seg):
            if d not in wanted or i<WARMUP:continue
            x=f.iloc[i];v=decide(f,cfg,i)
            core=_core_at(f,i,market) if market else {'status':'UNAVAILABLE','checks':[]}
            day=date.fromisoformat(d).isoformat()
            ema[day]=(float(x['ema20']),float(x['ema50']))
            observations.append(dict(date=day,completed=True,price_close=float(x['Close']),baseline=v.signal,
                buy_votes=v.buy_votes,sell_votes=v.sell_votes,hold_votes=v.hold_votes,risk_veto=bool(v.risk_veto),
                five_core=core.get('signal') if core['status']=='READY' else None,five_core_status=core['status'],
                five_core_checks=core.get('checks',[]),outcome_status='NOT_COMPUTED',vote_details=[]))
    return dict(status='READY',research_only=True,method='KRX_CONTIGUOUS_FIXED_RULES_V1',observations=observations,
        observation_count=len(observations),market_reference_status='READY' if market else 'UNAVAILABLE',
        role_statistics=[],ema20=[ema[d][0] if d in ema else None for d in visible],
        ema50=[ema[d][1] if d in ema else None for d in visible])
