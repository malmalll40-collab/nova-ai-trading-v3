"""Research-only ETF market context / stock PPS-shape comparison.
No constituent inference, production selection, database writes or orders.
Inputs are previously validated local archive panels, not authenticated here.
"""
import numpy as np
import pandas as pd
VERSION='NOVA-AAE-ETF-STOCK-CROSS-PROBE-V1'
PERIODS=(('2016_2019','20161128','20191231'),('2020_2023','20200101','20231231'),('2024_2026','20240101','20261125'))
RULES={'RESIDUAL5':('residual5',.002),'UNITS20':('units20',.03),'NAV_DISCOUNT':('discount',-.002)}
def etf_context(raw,days):
    if days!=sorted(set(days)) or raw.duplicated(['day','code']).any():raise ValueError('calendar/duplicate')
    seq={d:i for i,d in enumerate(days)}
    mapping={'코스피 200':'KOSPI','코스닥 150':'KOSDAQ'}
    d=raw[raw.idxname.isin(mapping)&~raw.name.fillna('').str.contains(r'레버리지|인버스|곱버스|[23]\s*[xX배]|숏|inverse|leveraged|액티브|커버드콜|채권혼합',case=False,regex=True)].copy()
    d['market']=d.idxname.map(mapping);d=d[d.day.isin(seq)].sort_values(['code','day']).reset_index(drop=True);d['seq']=d.day.map(seq)
    valid=(d.o>0)&(d.c>0)&(d.l>0)&(d.l<=d[['o','c']].min(axis=1))&(d.h>=d[['o','c']].max(axis=1))&(d.v>0)&(d.shares>0)&(d.idx>0)
    b=(d.code!=d.code.shift())|(d.idxname!=d.idxname.shift())|(d.seq.diff()!=1)|(d.c-d.chg!=d.c.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=b.cumsum();d=d[valid].copy();g=d.groupby('seg',sort=False)
    d['residual5']=d.c/g.c.shift(5)-d.idx/g.idx.shift(5);d['units20']=d.shares/g.shares.shift(20)-1;d['discount']=(d.c/d.nav-1).where(d.nav>0);d['bench20']=d.idx/g.idx.shift(20)-1
    d['liq']=d.turn.groupby(d.seg,sort=False).rolling(20).median().reset_index(level=0,drop=True).reindex(d.index)
    d=d[d.liq.ge(100_000_000)&np.isfinite(d[['residual5','units20','discount','bench20']]).all(axis=1)]
    q=d.groupby(['day','market']).agg(n_etfs=('code','size'),residual5=('residual5','median'),units20=('units20','median'),discount=('discount','median'),bench20=('bench20','median')).reset_index()
    q=q[q.n_etfs>=2].copy();q['source_day']=q.day;q['day']=q.day.map(dict(zip(days[:-1],days[1:])));q=q.dropna(subset=['day'])
    q['regime']=np.select([q.bench20.ge(.03),q.bench20.le(-.03)],['UP','DOWN'],default='SIDEWAYS')
    return q
def stock_shape_daily(raw,days,market):
    """Same conservative continuity screen; PPS shape only, not full selector."""
    if market not in ('KOSPI','KOSDAQ') or days!=sorted(set(days)) or raw.duplicated(['day','code']).any():raise ValueError('stock scope')
    if not raw.day.isin(days).all():raise ValueError('stock day')
    d=raw.sort_values(['code','day']).reset_index(drop=True).copy();d['seq']=d.day.map(dict(zip(days,range(len(days)))))
    valid=(d.o>0)&(d.c>0)&(d.l>0)&(d.l<=d[['o','c']].min(axis=1))&(d.h>=d[['o','c']].max(axis=1))&(d.v>0)&(d.shares>0)&(d.cap==d.c*d.shares)
    b=(d.code!=d.code.shift())|(d.seq.diff()!=1)|(d.c-d.chg!=d.c.shift())|(d.shares!=d.shares.shift())|~valid|~valid.shift(fill_value=False)
    d['seg']=b.cumsum();d=d[valid].reset_index(drop=True);g=d.groupby('seg',sort=False)
    def roll(s,n,op):return getattr(s.groupby(d.seg,sort=False).rolling(n),op)().reset_index(level=0,drop=True).reindex(d.index)
    r=d.c/g.c.shift(20)-1;grp=r.groupby(d.day);peer=grp.rank(pct=True).where(grp.transform('count')>=100)
    liq=roll(d.turn,20,'median')
    lo=roll(d.l,20,'min');hi=roll(d.h,20,'max');p20=(d.c-lo)/(hi-lo).where(hi>lo)
    lo=roll(d.l,120,'min');hi=roll(d.h,120,'max');p120=(d.c-lo)/(hi-lo).where(hi>lo)
    buy=g.o.shift(-1);sell=g.c.shift(-5);exact=g.seq.shift(-5).eq(d.seq+5)
    low=pd.concat([g.l.shift(-i) for i in range(1,6)],axis=1).min(axis=1)
    q=pd.DataFrame(dict(day=d.day,net=((sell*.9985)/(buy*1.0015)-1).where(exact)*100,stress=((sell*.997)/(buy*1.003)-1).where(exact)*100,mae=(low/buy-1).where(exact)*100,pps=p120.gt(1/3)&p120.le(2/3)&p20.gt(2/3)&peer.ge(.7)))
    q=q[peer.notna()&p20.notna()&p120.notna()&liq.ge(100_000_000)].copy()
    q['known']=q.net.notna();q['win']=q.net.gt(0).where(q.known);q['bad']=q.mae.le(-3).where(q.known)
    out=q.groupby(['day','pps']).agg(n=('known','size'),known=('known','sum'),net=('net','mean'),stress=('stress','mean'),win=('win','mean'),bad=('bad','mean')).reset_index()
    out['market']=market;return out
def join_daily(stock,context,days):
    if stock.duplicated(['day','market','pps']).any() or context.duplicated(['day','market']).any():raise ValueError('duplicate')
    prev=dict(zip(days[1:],days[:-1]))
    if not context.source_day.eq(context.day.map(prev)).all():raise ValueError('ETF information must be exactly prior session')
    p=stock[stock.pps].drop(columns='pps');n=stock[~stock.pps][['day','market','net']].rename(columns={'net':'other_net'})
    return p.merge(n,on=['day','market'],validate='one_to_one').merge(context,on=['day','market'],validate='one_to_one')
def block_ci(a,days):
    if a.empty:return None
    count=(len(days)+19)//20;ids={d:i//20 for i,d in enumerate(days)};a=a.assign(block=a.day.map(ids))
    a=a.assign(z=a.delta-a.groupby(['market','regime','year']).delta.transform('mean'))
    arr=[a[a.flag.eq(flag)].groupby('block').z.agg(['sum','count']).reindex(range(count),fill_value=0).to_numpy() for flag in (True,False)]
    if min((x[:,1]>0).sum() for x in arr)<5:return None
    draw=np.random.default_rng(20261205).integers(0,count,size=(2000,count));p,n=[x[draw].sum(axis=1) for x in arr];ok=(p[:,1]>0)&(n[:,1]>0)
    return [float(v) for v in np.quantile(p[ok,0]/p[ok,1]-n[ok,0]/n[ok,1],[.025,.975])] if ok.sum()>=1900 else None
def compare(q,days,flag):
    a=q.assign(flag=flag,year=q.day.str[:4]);a=a[a.net.notna()&a.other_net.notna()].copy();a['delta']=a.net-a.other_net
    def stats(x):
        return dict(days=len(x),candidate_rows=int(x.n.sum()),known=int(x.known.sum()),equal_day_net=float(x.net.mean()) if len(x) else None,equal_day_stress=float(x.stress.mean()) if len(x) else None,equal_day_win_pct=float(x.win.mean()*100) if len(x) else None,equal_day_mae3_pct=float(x.bad.mean()*100) if len(x) else None,equal_day_pps_vs_other=float(x.delta.mean()) if len(x) else None)
    matched=[]
    for key,g in a.groupby(['market','regime','year']):
        x=g[g.flag];y=g[~g.flag]
        if min(len(x),len(y))>=5:matched.append(dict(market=key[0],regime=key[1],year=key[2],flag_days=len(x),other_days=len(y),net_difference=float(x.net.mean()-y.net.mean()),pps_increment_difference=float(x.delta.mean()-y.delta.mean())))
    weights=[min(x['flag_days'],x['other_days']) for x in matched]
    return dict(flagged=stats(a[a.flag]),other=stats(a[~a.flag]),matched_cells=len(matched),matched_net_diff=float(np.average([x['net_difference'] for x in matched],weights=weights)) if weights else None,matched_pps_increment_diff=float(np.average([x['pps_increment_difference'] for x in matched],weights=weights)) if weights else None,residualized_block_ci=block_ci(a,days),matched=matched)
def report(q,days):
    if days!=sorted(set(days)) or q.duplicated(['day','market']).any():raise ValueError('scope')
    if not q.source_day.eq(q.day.map(dict(zip(days[1:],days[:-1])))).all():raise ValueError('lookahead')
    out={}
    for label,lo,hi in PERIODS:
        ds=[d for d in days if lo<=d<=hi][:-5];a=q[q.day.isin(ds)]
        if not ds:raise ValueError('missing period')
        out[label]={k:compare(a,ds,a[col].le(th) if k=='NAV_DISCOUNT' else a[col].ge(th)) for k,(col,th) in RULES.items()}
    return dict(version=VERSION,results=out,source_verified_by_module=False,official_constituents_verified=False,publication_verified=False,distribution_adjusted=False,independent_future_verified=False,live_promotion_authorized=False,orders_enabled=False)
def self_test():
    days=pd.bdate_range('2019-01-01',periods=150).strftime('%Y%m%d').tolist();p=np.arange(100.,250.)
    raw=pd.concat([pd.DataFrame(dict(day=days,code=c,name='ETF sample',o=p,c=p,h=p+1,l=p-1,v=100.,chg=1.,turn=200000000.,shares=1000.,nav=p/.995,idxname='코스피 200',idx=p)) for c in ('000001','000002')],ignore_index=True)
    ctx=etf_context(raw,days);assert len(ctx)>0 and ctx.source_day.eq(ctx.day.map(dict(zip(days[1:],days[:-1])))).all()
    assert np.allclose(ctx.residual5,0) and np.allclose(ctx.discount,-.005)
    s=pd.DataFrame([dict(day=days[-2],market='KOSPI',pps=p,net=1.,stress=.7,win=.5,bad=.3,n=100,known=100) for p in (True,False)])
    assert len(join_daily(s,ctx,days))==1
    bad=ctx.copy();bad.loc[bad.index[0],'source_day']=bad.iloc[0].day
    try:join_daily(s,bad,days)
    except ValueError:pass
    else:raise AssertionError('lookahead accepted')
    # Small stock universe: unavailable peer rank, not fabricated candidates.
    stock=raw.assign(cap=raw.c*raw.shares)
    assert stock_shape_daily(stock,days,'KOSPI').empty
    print('AAE_ETF_STOCK_CROSS_OK')
if __name__=='__main__':self_test()
