"""Frozen PPS v1 research only. No order or live ranking integration."""
import hashlib,json,math
from datetime import date,datetime,time,timedelta
import numpy as np
import pandas as pd
from research_energy_pro.selector import canonical,select
PROTOCOL="NOVA-PPS-20261205-V1"
FIRST_DECISION="20261207"
LAST_DECISION="20261229"
PARAMS=dict(position120_lower=1/3,position120_upper=2/3,position20_lower=2/3,peer_rank_min=.7,peer_count_min=100,core_position120_min=.9,volume_ratio_min=1.1,atr_ratio_max=.04,ema_distance_max=1.5,core_score_min=3,hold_sessions=5,cost_bps_per_side=15)
def digest(x):return hashlib.sha256(canonical(x).encode()).hexdigest()
def segments(raw,days):
    if not days or days!=sorted(set(days)):raise ValueError("calendar")
    fields=['market','BAS_DD','ISU_CD','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','TDD_CLSPRC','ACC_TRDVOL','CMPPREVDD_PRC','LIST_SHRS','MKTCAP']
    d=raw[fields].rename(columns=dict(zip(fields,['market','day','code','o','h','l','c','v','chg','shares','cap']))).copy()
    if d.duplicated(['code','day']).any() or sorted(d.day.unique())!=days or not d.groupby('day').market.nunique().eq(2).all():raise ValueError("coverage/duplicate")
    if not d.code.str.fullmatch(r'[0-9A-Z]{6}').all() or set(d.market)!={'KOSPI','KOSDAQ'}:raise ValueError("identity")
    for k in ['o','h','l','c','v','chg','shares','cap']:d[k]=pd.to_numeric(d[k],errors='coerce')
    d=d.sort_values(['code','day']).reset_index(drop=True);d['seq']=d.day.map(dict(zip(days,range(len(days)))))
    valid=(d.o>0)&(d.c>0)&(d.l>0)&(d.l<=d[['o','c']].min(axis=1))&(d.h>=d[['o','c']].max(axis=1))&(d.v>0)&(d.shares>0)&(d.cap==d.c*d.shares)
    bound=(d.code!=d.code.shift())|(d.market!=d.market.shift())|(d.seq.diff()!=1)|(d.c-d.chg!=d.c.shift())|(d.shares!=d.shares.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=bound.cumsum()
    return d.loc[valid].reset_index(drop=True)
def features(raw,days,day):
    if days[-1]!=day:raise ValueError("future data forbidden")
    d=segments(raw,days);g=d.groupby('seg',sort=False)
    def roll(s,n,op):return getattr(s.groupby(d.seg,sort=False).rolling(n),op)().reset_index(level=0,drop=True).reindex(d.index)
    prev=g.c.shift()
    tr=pd.concat([d.h-d.l,(d.h-prev).abs(),(d.l-prev).abs()],axis=1).max(axis=1)
    atr=roll(tr,14,'mean')
    ema=g.c.ewm(span=20,adjust=False).mean().reset_index(level=0,drop=True).reindex(d.index)
    d['atr_pct']=atr/d.c;d['vr']=d.v/roll(g.v.shift(),20,'mean');d['dist_atr']=(d.c-ema)/atr;d['ret20']=d.c/g.c.shift(20)-1
    for n in (20,120):
        lo=roll(d.l,n,'min');hi=roll(d.h,n,'max');d[f'p{n}']=(d.c-lo)/(hi-lo).where(hi>lo)
    x=d.loc[d.day.eq(day),['code','market','p20','p120','atr_pct','vr','dist_atr','ret20']].copy()
    x['peer_rs']=x.groupby('market').ret20.rank(pct=True);x['peer_count']=x.groupby('market').ret20.transform('count')
    x.loc[x.peer_count<PARAMS['peer_count_min'],'peer_rs']=np.nan
    return x
def flags(r):
    keys=('p20','p120','atr_pct','vr','dist_atr','peer_rs')
    if r is None or any(not math.isfinite(float(r[k])) for k in keys) or r['atr_pct']<=0 or r['vr']<=0:
        return dict(status='UNAVAILABLE',selected_pps=None,core_pps=None,score=None)
    p=PARAMS
    if not (0<=r['p20']<=1 and 0<=r['p120']<=1 and 0<=r['peer_rs']<=1):raise ValueError("feature bounds")
    score=sum((r['vr']>=p['volume_ratio_min'],r['atr_pct']<=p['atr_ratio_max'],r['peer_rs']>=p['peer_rank_min'],0<=r['dist_atr']<=p['ema_distance_max']))
    return dict(status='READY',selected_pps=bool(p['position120_lower']<r['p120']<=p['position120_upper'] and r['p20']>p['position20_lower'] and r['peer_rs']>=p['peer_rank_min']),core_pps=bool(r['p120']>=p['core_position120_min'] and score>=p['core_score_min']),score=int(score))
def window(now,configured,eligible):
    from research_energy_pro.cloud_runner import KST
    local=now.astimezone(KST)
    entry=local.strftime('%Y%m%d')
    if entry not in configured or not time(8,0)<=local.time()<time(8,55):return None
    i=configured.index(entry)
    if i==0:return None
    day=configured[i-1]
    if not FIRST_DECISION<=day<=LAST_DECISION or not eligible or eligible[-1]!=day:return None
    return day,entry
def make_receipt(day,entry,rows,feature_frame,source_sha):
    if not FIRST_DECISION<=day<=LAST_DECISION or entry<=day or len(source_sha)!=64 or any(c not in '0123456789abcdef' for c in source_sha):raise ValueError("protocol scope")
    s=select(day,rows)
    lookup=feature_frame.set_index('code').to_dict('index')
    records=[]
    for row in sorted(rows,key=lambda r:r['code']):
        c=row['code'];lanes=[k for k in ('atr','energy','pro') if c in s[k]]
        if row['core']:lanes.append('core_eligible_scope')
        if not lanes:continue
        f=lookup.get(c);q=flags(f)
        v=None if q['status']!='READY' else {k:float(f[k]) for k in ('p20','p120','atr_pct','vr','dist_atr','peer_rs')}
        records.append(dict(code=c,market=None if f is None else f['market'],lanes=lanes,features=v,**q))
    body=dict(protocol=PROTOCOL,parameters=PARAMS,decision_day=day,entry_day=entry,source_sha256=source_sha,records=records,selection=s,kind='PREOPEN_RESEARCH_DRAFT',research_only=True,orders_enabled=False,external_timestamp_verified=False,prospective_receipt=False,ai_lane_status='NOT_AVAILABLE',core_scope='selector eligible universe, not full 5-Core historical universe')
    return dict(payload=body,sha256=digest(body))
def evaluate(receipt,raw,days,created_at):
    """created_at must come from independently fetched GitHub artifact metadata.
    Evaluate 5 exact later sessions. Unknown is explicit; never substitute prices.
    """
    from research_energy_pro.cloud_runner import KST
    p=receipt['payload']
    if digest(p)!=receipt['sha256'] or p['protocol']!=PROTOCOL or p['parameters']!=PARAMS or p['orders_enabled'] is not False:raise ValueError("receipt")
    day=p['decision_day'];entry=p['entry_day']
    if day not in days or days.index(day)+1>=len(days) or days[days.index(day)+1]!=entry:raise ValueError("entry identity")
    cutoff=datetime.combine(date.fromisoformat(entry),time(9),KST)
    lower=datetime.combine(date.fromisoformat(entry),time(8),KST)
    if created_at.tzinfo is None or not lower<=created_at<cutoff:raise ValueError("late/unverified artifact")
    i=days.index(day)
    if i+5>=len(days):return dict(status='PENDING',decision_day=day,orders_enabled=False)
    horizon=days[i:i+6]
    d=segments(raw[raw.BAS_DD.isin(horizon)],horizon)
    subset=d.set_index(['code','day'])
    outcomes=[]
    for r in p['records']:
        c=r['code'];q=dict(code=c,lanes=r['lanes'],selected_pps=r['selected_pps'],core_pps=r['core_pps'],status='UNKNOWN')
        try:
            a=subset.loc[[(c,x) for x in days[i:i+6]]]
            if a.seg.nunique()!=1 or a.market.nunique()!=1 or a.market.iloc[0]!=r['market']:raise ValueError("continuity")
            buy=float(a.o.iloc[1]);sell=float(a.c.iloc[-1])
            q.update(status='KNOWN',net_pct=(sell*(1-.0015)/(buy*(1+.0015))-1)*100,stress_pct=(sell*(1-.003)/(buy*(1+.003))-1)*100,mae_pct=(float(a.l.iloc[1:].min())/buy-1)*100)
        except (KeyError,ValueError):pass
        outcomes.append(q)
    return dict(status='EVALUATED',decision_day=day,entry_day=entry,exit_day=days[i+5],receipt_sha256=receipt['sha256'],outcomes=outcomes,research_only=True,orders_enabled=False)
def self_test():
    good=dict(p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)
    assert flags(good)['selected_pps'] and not flags(good)['core_pps']
    assert flags(dict(good,p120=.95))['core_pps']
    assert not flags(dict(good,peer_rs=.69))['selected_pps']
    assert not flags(dict(good,p120=1/3))['selected_pps']
    assert flags(dict(good,p120=2/3))['selected_pps']
    assert not flags(dict(good,p20=2/3))['selected_pps']
    assert flags(dict(good,peer_rs=float('nan')))['selected_pps'] is None
    from research_energy_pro.cloud_runner import KST
    ds=['20261204','20261207','20261208']
    assert window(datetime(2026,12,8,8,10,tzinfo=KST),ds,ds[:-1])==('20261207','20261208')
    assert window(datetime(2026,12,8,9,0,tzinfo=KST),ds,ds[:-1]) is None
    assert window(datetime(2026,12,7,8,10,tzinfo=KST),ds,ds[:1]) is None
    # Two markets, 130 continuous synthetic sessions. No future labels in features.
    dates=pd.bdate_range('2026-06-01',periods=130).strftime('%Y%m%d').tolist()
    raw=[]
    for market,code in [('KOSPI','000001'),('KOSDAQ','000002')]:
        for j,dd in enumerate(dates):
            px=100+j;raw.append(dict(market=market,BAS_DD=dd,ISU_CD=code,TDD_OPNPRC=px,TDD_HGPRC=px+2,TDD_LWPRC=px-2,TDD_CLSPRC=px,ACC_TRDVOL=100,CMPPREVDD_PRC=1,LIST_SHRS=1000,MKTCAP=px*1000))
    a=pd.DataFrame(raw);f=features(a,dates,dates[-1])
    assert len(f)==2 and f.p120.notna().all() and f.peer_rs.isna().all()
    try:features(a,dates,dates[-2])
    except ValueError:pass
    else:raise AssertionError("lookahead")
    a.loc[(a.ISU_CD=='000001')&(a.BAS_DD==dates[-10]),'CMPPREVDD_PRC']=9
    f=features(a,dates,dates[-1]);assert pd.isna(f.set_index('code').loc['000001','p120'])
    # Exercise actual outcome path, missing stocks, future horizon and late receipt rejection.
    hd=['20261207','20261208','20261209','20261210','20261211','20261214']
    rr=[]
    for market,code in [('KOSPI','000001'),('KOSDAQ','000002')]:
        for j,dd in enumerate(hd):
            px=100+j;rr.append(dict(market=market,BAS_DD=dd,ISU_CD=code,TDD_OPNPRC=px,TDD_HGPRC=px+2,TDD_LWPRC=px-2,TDD_CLSPRC=px,ACC_TRDVOL=100,CMPPREVDD_PRC=1,LIST_SHRS=1000,MKTCAP=px*1000))
    raw=pd.DataFrame(rr)
    p=dict(protocol=PROTOCOL,parameters=PARAMS,decision_day=hd[0],entry_day=hd[1],orders_enabled=False,records=[dict(code='000001',market='KOSPI',lanes=['atr'],selected_pps=True,core_pps=False),dict(code='000003',market='KOSPI',lanes=['atr'],selected_pps=False,core_pps=False)])
    receipt=dict(payload=p,sha256=digest(p));stamp=datetime(2026,12,8,8,30,tzinfo=KST)
    out=evaluate(receipt,raw,hd,stamp)
    assert out['status']=='EVALUATED' and out['exit_day']==hd[-1]
    assert out['outcomes'][0]['status']=='KNOWN' and out['outcomes'][1]['status']=='UNKNOWN'
    assert abs(out['outcomes'][0]['net_pct']-(105*(1-.0015)/(101*(1+.0015))-1)*100)<1e-10
    assert out['outcomes'][0]['stress_pct']<out['outcomes'][0]['net_pct']
    assert evaluate(receipt,raw[raw.BAS_DD!=hd[-1]],hd[:-1],stamp)['status']=='PENDING'
    try:evaluate(receipt,raw,hd,datetime(2026,12,8,9,tzinfo=KST))
    except ValueError:pass
    else:raise AssertionError("late receipt")
    print('PPS_FROZEN_SYNTHETIC_OK')
if __name__=='__main__':self_test()
