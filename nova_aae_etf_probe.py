"""ETF independent retrospective probe; research only, never enables live decisions."""
import numpy as np
import pandas as pd
from research_energy_pro.pps_robustness import block_interval
VERSION='NOVA-AAE-ETF-PROBE-V1'
PERIODS=[('2016_2019','20161128','20191231'),('2020_2023','20200101','20231231'),('2024_2026','20240101','20261125')]
RULES={
 'PPS_SHAPE':'120d position (1/3,2/3], 20d position >2/3, ETF-wide ret20 rank >=.7',
 'NAV_DISCOUNT_TREND':'discount -1% to -0.2%, ret20 and ret5 positive',
 'INDEX_RELATIVE_STRENGTH':'prior-day 20d ETF return minus own index >=2%, ret20 positive, volume ratio >=1.1',
 'SHARE_EXPANSION_TREND':'20d listed units growth >=3%, ret20 and ret5 positive, abs premium <=1%',
}
NEEDS={'PPS_SHAPE':['p120','p20','peer'],'NAV_DISCOUNT_TREND':['discount','ret20','ret5'],'INDEX_RELATIVE_STRENGTH':['excess','ret20','vr'],'SHARE_EXPANSION_TREND':['share_growth','ret20','ret5','discount']}
def panel(raw,days):
    if not days or days!=sorted(set(days)) or raw.duplicated(['day','code']).any():raise ValueError('calendar/duplicate')
    d=raw[raw.day.isin(days)].sort_values(['code','day']).reset_index(drop=True).copy();d['seq']=d.day.map(dict(zip(days,range(len(days)))))
    valid=(d.o>0)&(d.c>0)&(d.l>0)&(d.l<=d[['o','c']].min(axis=1))&(d.h>=d[['o','c']].max(axis=1))&(d.v>0)&(d.shares>0)
    # ETF share issuance/redemption is not by itself a price discontinuity.
    bound=(d.code!=d.code.shift())|(d.seq.diff()!=1)|(d.c-d.chg!=d.c.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=bound.cumsum();d=d[valid].reset_index(drop=True)
    def roll(s,n,op):return getattr(s.groupby(d.seg,sort=False).rolling(n),op)().reset_index(level=0,drop=True).reindex(d.index)
    def lag(s,n):return s.groupby(d.seg,sort=False).shift(n)
    d['ret20']=d.c/lag(d.c,20)-1;d['ret5']=d.c/lag(d.c,5)-1;d['vr']=d.v/roll(lag(d.v,1),20,'mean');d['liq']=roll(d.turn,20,'median')
    for n in (20,120):
        lo=roll(d.l,n,'min');hi=roll(d.h,n,'max');d[f'p{n}']=(d.c-lo)/(hi-lo).where(hi>lo)
    group=d.groupby('day').ret20;d['peer']=group.rank(pct=True).where(group.transform('count')>=100)
    d['discount']=(d.c/d.nav-1).where(d.nav>0);d['share_growth']=d.shares/lag(d.shares,20)-1
    ig=((d.idxname!=d.idxname.shift())|(d.seg!=d.seg.shift())|~(d.idx>0)|~(d.idx.shift()>0)).cumsum()
    idxret=d.idx.groupby(ig).shift(1)/d.idx.groupby(ig).shift(21)-1
    d['excess']=lag(d.c,1)/lag(d.c,21)-1-idxret
    d['lever_name']=d.name.fillna('').str.contains(r'레버리지|인버스|곱버스|[23]\s*[xX배]|숏|inverse|leveraged',case=False,regex=True)
    buy=lag(d.o,-1);sell=lag(d.c,-5);exact=lag(d.seq,-5).eq(d.seq+5);low=pd.concat([lag(d.l,-i) for i in range(1,6)],axis=1).min(axis=1)
    d['net']=((sell*.9985)/(buy*1.0015)-1).where(exact)*100
    d['stress']=((sell*.997)/(buy*1.003)-1).where(exact)*100
    d['mae']=(low/buy-1).where(exact)*100
    return d[['day','code','lever_name','p20','p120','ret20','ret5','vr','peer','discount','share_growth','excess','liq','net','stress','mae']]
def masks(d):
    return {'PPS_SHAPE':d.p120.gt(1/3)&d.p120.le(2/3)&d.p20.gt(2/3)&d.peer.ge(.7),'NAV_DISCOUNT_TREND':d.discount.between(-.01,-.002)&d.ret20.gt(0)&d.ret5.gt(0),'INDEX_RELATIVE_STRENGTH':d.excess.ge(.02)&d.ret20.gt(0)&d.vr.ge(1.1),'SHARE_EXPANSION_TREND':d.share_growth.ge(.03)&d.ret20.gt(0)&d.ret5.gt(0)&d.discount.abs().le(.01)}
def stats(a):
    b=a[a.net.notna()];k=len(b)
    return dict(n=len(a),known=k,unknown=len(a)-k,mean=float(b.net.mean()) if k else None,win=float(b.net.gt(0).mean()*100) if k else None,stress=float(b.stress.mean()) if k else None,mae3=float(b.mae.le(-3).mean()*100) if k else None,days=int(b.day.nunique()))
def compare(q,mask,days):
    a=q.assign(flag=mask);p=stats(a[a.flag]);n=stats(a[~a.flag]);b=a[a.net.notna()].copy()
    m=b.groupby(['day','flag']).net.mean().unstack().reindex(columns=[True,False]).dropna();delta=float((m[True]-m[False]).mean()) if len(m) else None
    ci=block_interval(a.rename(columns={'flag':'pps','net':'net_pct'}),days)['interval'];fail=[]
    if min(p['known'],n['known'])<50:fail.append('sample')
    if any(t['n']==0 or t['known']/t['n']<.95 for t in (p,n)):fail.append('coverage')
    if p['mean'] is None or p['mean']<=0:fail.append('net')
    if p['stress'] is None or p['stress']<=0:fail.append('stress')
    if p['mean'] is None or n['mean'] is None or p['mean']<=n['mean']:fail.append('incremental')
    if p['mae3'] is None or n['mae3'] is None or p['mae3']>n['mae3']:fail.append('risk')
    if len(m)<30 or delta is None or delta<=0:fail.append('matched')
    if ci is None or ci[0]<=0:fail.append('interval')
    return dict(candidate=p,other=n,matched_days=len(m),matched_delta=delta,ci=ci,failures=fail,review_pass=not fail)
def report(d,days,raw_rows):
    result={}
    for scope,f in [('non_flagged_names',~d.lever_name),('flagged_names',d.lever_name)]:
        q=d[f&d.liq.ge(100_000_000)].copy();result[scope]={}
        for label,start,end in PERIODS:
            ds=[x for x in days if start<=x<=end][:-5]
            if not ds:raise ValueError('missing period')
            a=q[q.day.isin(ds)];rr={}
            for k,mask in masks(a).items():
                available=np.isfinite(a[NEEDS[k]].to_numpy(dtype=float)).all(axis=1);rr[k]=compare(a[available],mask[available],ds);rr[k]['unavailable_features']=int((~available).sum())
            result[scope][label]=dict(decision_days=len(ds),liquid_rows=len(a),rules=rr)
    return dict(version=VERSION,rules=RULES,raw_rows=raw_rows,sessions=len(days),valid_price_rows=len(d),flagged_name_rows=int(d.lever_name.sum()),periods=PERIODS,hold_sessions=5,cost_bps_per_side=15,stress_bps_per_side=30,liquidity_median_20day_min_krw=100000000,scope_warning='name flags not definitive; ETF rank heterogeneous',source_verified_by_module=False,nav_timing_verified=False,distribution_adjusted=False,index_timing_verified=False,independent_future_verified=False,multiple_testing_adjusted=False,portfolio_simulation=False,live_promotion_authorized=False,orders_enabled=False,results=result)
def self_test():
    days=pd.bdate_range('2020-01-01',periods=150).strftime('%Y%m%d').tolist();n=len(days);p=np.arange(100,100+n,dtype=float)
    a=pd.DataFrame(dict(day=days,code='000001',name='ETF sample',c=p,o=p,h=p+1,l=p-1,chg=1,v=100.,turn=200000000.,shares=np.where(np.arange(n)>100,2000.,1000.),nav=p/.995,idxname='index',idx=p))
    b=panel(a,days);assert b.p120.iloc[-1]>0 and b.share_growth.iloc[110]==1 and b.net.iloc[-5:].isna().all()
    assert abs(b.net.iloc[120]-((225*.9985)/(221*1.0015)-1)*100)<1e-10
    a.loc[130,'chg']=99;assert pd.isna(panel(a,days).net.iloc[125]);assert not masks(b)['PPS_SHAPE'].any()
    assert compare(b,masks(b)['PPS_SHAPE'],days)['review_pass'] is False
    print('ETF_PROBE_SYNTHETIC_OK')
if __name__=='__main__':self_test()
